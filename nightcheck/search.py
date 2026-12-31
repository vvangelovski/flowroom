"""Finite breadth-first exploration. No dependency on Flowroom."""

from collections import deque
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass

type Path = tuple[str, ...]


@dataclass
class Space[S: Hashable]:
    paths: dict[S, Path]
    arcs: dict[S, dict[str, S]]
    terminals: dict[S, str]
    cuts: set[S]

    def witness(self, condition: Callable[[S], bool]) -> Path | None:
        return next((p for s, p in self.paths.items() if condition(s)), None)

    def dead(self, s: S) -> bool:
        return s not in self.terminals and s not in self.cuts and not self.arcs[s]

    def trapped(self) -> set[S]:
        """No route to completion or any unexplored successor."""
        possible = self.cuts | {s for s, name in self.terminals.items() if name == "completed"}
        while (
            more := {s for s, out in self.arcs.items() if possible.intersection(out.values())}
            - possible
        ):
            possible.update(more)
        return self.paths.keys() - possible

    def closed(self, root: S) -> bool:
        """All reachable nodes can return to root, with no frontier."""
        forward = {root}
        while more := {t for s in forward for t in self.arcs[s].values()} - forward:
            forward.update(more)
        if forward.intersection(self.cuts) or not self.arcs[root]:
            return False
        back = {root}
        while more := {s for s in forward if back.intersection(self.arcs[s].values())} - back:
            back.update(more)
        return back == forward

    def cycle(self, *, closed_only: bool = False) -> tuple[Path, Path] | None:
        """Minimum total stem + nonempty loop length, no fairness filter."""
        best = None
        for root, stem in self.paths.items():
            if closed_only and not self.closed(root):
                continue
            todo: deque[tuple[S, Path]] = deque([(root, ())])
            seen = {root}
            while todo:
                s, path = todo.popleft()
                for action, t in self.arcs[s].items():
                    more = path + (action,)
                    if t == root:
                        if best is None or len(stem) + len(more) < len(best[0]) + len(best[1]):
                            best = (stem, more)
                        todo.clear()
                        break
                    if t not in seen:
                        seen.add(t)
                        todo.append((t, more))
        return best

    def report(self) -> dict:
        goal = self.witness(lambda s: self.terminals.get(s) == "completed")
        cycle = self.cycle()
        return {
            "states": len(self.paths),
            "edges": sum(map(len, self.arcs.values())),
            "cut": len(self.cuts),
            "completion": "reachable"
            if goal is not None
            else "unknown"
            if self.cuts
            else "unreachable",
            "shortest": goal,
            "deadlock": self.witness(self.dead),
            "cycle": cycle,
            "closed_cycle": self.cycle(closed_only=True),
            "trapped": self.witness(self.trapped().__contains__),
        }


def explore[S: Hashable](
    initial: S,
    successors: Callable[[S], Iterable[tuple[str, S]]],
    terminal: Callable[[S], str | None],
    *,
    states: int,
    depth: int,
) -> Space[S]:
    if states < 1 or depth < 0:
        raise ValueError("Invalid budget")
    graph: Space[S] = Space({initial: ()}, {}, {}, set())
    todo = deque([initial])
    while todo:
        s = todo.popleft()
        path = graph.paths[s]
        arcs: dict[str, S] = {}
        graph.arcs[s] = arcs
        if status := terminal(s):
            graph.terminals[s] = status
            continue
        seen = set()
        for label, target in successors(s):
            if label in seen:
                raise ValueError(f"Duplicate action {label}")
            seen.add(label)
            if len(path) >= depth or (target not in graph.paths and len(graph.paths) >= states):
                graph.cuts.add(s)
                continue
            arcs[label] = target
            if target not in graph.paths:
                graph.paths[target] = path + (label,)
                todo.append(target)
    return graph


def exact(actual: object, expected: object) -> None:
    if type(actual) is not type(expected) or actual != expected:
        raise AssertionError((actual, expected))
