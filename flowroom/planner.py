def branches(r, app):
    if r.definition != app.definition(
        r.domain, r.definition["version"]
    ) or r.decision != app.decide(r.domain, r.policy, r.decision["facts"]):
        raise ValueError("Inconsistent snapshot")
    return app.roles(r.definition, r.decision["route"])


def preview(r, app, w=2, p=2):
    if (
        r.state != "pending"
        or w < r.definition["version"]
        or p < r.policy
        or (w, p) == (r.definition["version"], r.policy)
    ):
        raise ValueError("Invalid migration")
    d = app.definition(r.domain, w)
    decision = app.decide(r.domain, p, r.decision["facts"])
    return {
        "id": r.pk,
        "revision": r.revision,
        "old": branches(r, app),
        "new": app.roles(d, decision["route"]),
        "reset": list(r.votes),
        "definition": d,
        "decision": decision,
    }


class PreviewBatch:
    """Bounded memoization for pure, pinned JSON definitions within a single read batch."""

    def __init__(self, app, *, size=512, bind=None):
        import json
        from functools import lru_cache

        if type(size) is not int or not 1 <= size <= 8192:
            raise ValueError("Use a cache size from 1 to 8192")
        self.app = app if bind is None else BoundPreview(app, bind, size=min(64, size))
        self.enabled = True
        self.samples = 0
        self.roles = app.roles

        @lru_cache(maxsize=size)
        def definition(domain, version):
            return json.dumps(app.definition(domain, version), allow_nan=False)

        @lru_cache(maxsize=size)
        def decide(domain, policy, encoded):
            return json.dumps(
                self.app.decide(domain, policy, json.loads(encoded)), allow_nan=False
            )

        self._definition = definition
        self._decide = decide

    def definition(self, domain, version):
        import json

        if not self.enabled:
            return self.app.definition(domain, version)
        return json.loads(self._definition(domain, version))

    def decide(self, domain, policy, facts):
        import json

        if not self.enabled:
            return self.app.decide(domain, policy, facts)
        self.samples += 1
        if self.samples % 64 == 0:
            info = self._decide.cache_info()
            if info.hits * 4 < info.misses:
                self.enabled = False
                self._definition.cache_clear()
                self._decide.cache_clear()
                return self.app.decide(domain, policy, facts)
        return json.loads(
            self._decide(domain, policy, json.dumps(facts, sort_keys=True, allow_nan=False))
        )

    def preview(self, review, *, workflow, policy):
        return preview(review, self, workflow, policy)


class BoundPreview:
    """Bind pure immutable policy evaluators once per version, without caching facts.

    bind(domain, policy) returns a callable from facts to a fresh receipt.
    Definitions are still verified for each source row.
    """

    def __init__(self, app, bind, *, size=64):
        from functools import lru_cache

        if type(size) is not int or not 1 <= size <= 8192:
            raise ValueError("Invalid binding cache")
        self.definition = app.definition
        self.roles = app.roles
        self._resolve = lru_cache(maxsize=size)(bind)

    def decide(self, domain, policy, facts):
        return self._resolve(domain, policy)(facts)

    def preview(self, review, *, workflow, policy):
        return preview(review, self, workflow, policy)

    def clear(self):
        self._resolve.cache_clear()
