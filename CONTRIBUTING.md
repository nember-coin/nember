Contributing to Nember
======================

Bug reports, fixes, tests and better explanations are welcome.

- **Bugs:** open an [issue](https://github.com/nember-coin/nember/issues) with
  the version, the system and the steps that show the problem.
- **Security problems:** never in a public issue. Report them privately, as
  described in [SECURITY.md](SECURITY.md).
- **Questions about use:** see the guides at <https://nember.org/docs/>.

Pull requests
-------------

1. Branch from `main`. All changes reach `main` through a pull request.
2. Keep one change per pull request and say what it does, why, and how you
   tested it.
3. Build and run the tests as described in
   [doc/build-nember.md](doc/build-nember.md). New behaviour needs a test.
4. Follow the style of the code around your change. The inherited
   [developer notes](doc/developer-notes.md) describe it.

Changes to the network rules
----------------------------

Changes that affect consensus are kept as small as possible and need a strong
reason. Each one is recorded in [doc/CHANGES.md](doc/CHANGES.md) with what
changed, why, and how it was tested. Changes to the mining algorithm follow
[doc/ALGORITHM-POLICY.md](doc/ALGORITHM-POLICY.md).

These are not accepted: a premine, developer or hidden fees, and privacy
features.

License
-------

By contributing you agree that your work is released under the MIT license; see
[COPYING](COPYING). Keep the existing copyright notices. If you include work by
someone else, name the source and its license.
