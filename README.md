# outside-check

Checks a few VictVest addresses from GitHub's servers every 5 minutes and posts one line in our team chat when they stop answering, once more every 3 hours while they stay down, and once when they work again.

- What it checks and the rules: `check.py`
- Schedule and state: `.github/workflows/outside-check.yml` (state lives on the `state` branch)
- Test: Actions, outside-check, Run workflow, set `test_url` to a dead address. It posts one TEST line and keeps no state.
