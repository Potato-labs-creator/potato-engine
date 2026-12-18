# Contributing

Thanks for taking a look. This is a small project; issues and pull requests are welcome.

## Before you open a pull request

1. Python 3.11+ and Git, no third-party packages.
2. Run the tests from the repository root:

       python3 -m unittest -v
       (cd workflow && python3 -m unittest -v)
       python3 walkthrough.py --yes

3. The sandbox tests are opt-in. On a disposable Debian/Ubuntu machine with Bubblewrap installed, as a non-root user:

       POTATO_TEST_COMPONENTS=1 python3 -m unittest -v test_qualification.ComponentTests
       POTATO_TEST_SANDBOX=1 python3 -m unittest -v test_qualification.EndToEndTests

## Rules for changes

- Keep the standard-library-only rule unless there is a strong reason.
- A new layer must follow the four rules in [LAYERS.md](LAYERS.md): go through the decision, use the least rights, write to the journal, document its status honestly.
- Add a test for every refusal path you introduce, not only the happy path.
- Say what you tested and where. "Implemented", "tested" and "verified on a real host" are different claims.

## AI-assisted contributions

Welcome, and expected: the project itself is built that way. Review the diff yourself and keep the explanation in the pull request.
