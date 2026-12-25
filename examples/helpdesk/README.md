# Help desk example

The help desk of an agency that works for several companies, with clients, projects, tickets and
replies. Everyone uses the same admin, and nobody sees another company's tickets.

- `tickets/models.py`: `visible_to()` decides who sees what
- `tickets/admin.py`: the `ModelAdmin` classes. "Clients:" in a comment marks what's easy to miss
- `tickets/roles.py`: the permissions of each role
- `../tests_helpdesk/test_access.py`: one client tries to reach another's data

[How to run it, and what to try](../../docs/guides/example-project.md#the-help-desk)
