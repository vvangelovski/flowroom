# Evaluation boundaries

Run local tools only on trusted workspaces. Documentation examples, test runners and baseline code execute Python. Studio is a local developer tool. Keep it on loopback and use sanitized histories. The example Django application and its database helper assume the supplied models and permission backend.

Derive actor identity from an authenticated host. Filter objects and inboxes by tenant before authorization. Treat receipt keys as retry identifiers, never as proof of access. Restrict database access and protect backups, logs and exports under the same retention rules as active cases. Avoid facts caching for sensitive inputs.

A private reporting channel and maintainer response policy have yet to be designated. For internal evaluation, report concerns privately to the project owner with a minimal sanitized reproduction. Keep sensitive information out of public issues.
