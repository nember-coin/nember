# Building Nember Core

The release files of Nember Core are built from this repository with the
scripts in [.github/scripts](../.github/scripts), inside an `ubuntu:20.04`
container (Ravencoin Core 4.8.0's build scripts expect gcc 9). The
[Build](../.github/workflows/build.yml) workflow does this for Linux and
Windows, and the [macOS](../.github/workflows/macos.yml) workflow
cross-compiles for macOS. You can run the same steps on any computer with
Docker.

All dependencies are built from source by the [depends](../depends) system, so
the only thing your computer needs is Docker and about 6 GB of free disk
(a Linux build of 4.8.8 used 5.5 GB, of which 560 MB are the dependencies).

## Linux (x86_64)

```sh
git clone https://github.com/nember-coin/nember.git
cd nember
docker run --rm -it -e DEBIAN_FRONTEND=noninteractive \
  -v "$PWD":/src -w /src ubuntu:20.04 bash
```

Inside the container:

```sh
.github/scripts/00-install-deps.sh linux
.github/scripts/02-copy-build-dependencies.sh linux "$PWD"
./autogen.sh
.github/scripts/04-configure-build.sh linux "$PWD"
make -j"$(nproc)"
make check            # unit tests, optional
```

The programs are then `src/nemberd`, `src/nember-cli` and `src/qt/nember-qt`,
the same three as in the release package. Check the result with
`./src/nemberd -version`. A build without git information shows the version
as `v4.8.8.0-unk`; release builds show the commit, for example
`v4.8.8.0-8cf0aee`.

The whole Linux build took about 25 minutes on a 12-thread computer, most of
it for the dependencies. They stay in `depends/` and are reused by the next
build.

## Windows (64-bit, cross-compiled)

The same container, with `windows` instead of `linux`:

```sh
.github/scripts/00-install-deps.sh windows
.github/scripts/02-copy-build-dependencies.sh windows "$PWD"
./autogen.sh
.github/scripts/04-configure-build.sh windows "$PWD"
make -j"$(nproc)"
```

Use a fresh copy of the repository (or `make distclean`) when you switch
between Linux and Windows.

## Release packages

`.github/scripts/06-package.sh <linux|windows|osx> "$PWD" main` packs the
programs the way the release files are packed, into the `release/` folder, and
writes a `.sha256sum` file next to each package. The Docker image is built from the Linux package with
[contrib/docker/Dockerfile](../contrib/docker/Dockerfile).

The builds are not yet reproducible: a file you build yourself will work the
same but will not have the same checksum as the release file. To check a
release, use the signed `SHA256SUMS` file of the release and the key in
[contrib/verify](../contrib/verify).

## Tests

- Unit tests: `make check`.
- Functional tests: `test/functional/test_runner.py` (needs Python 3.11 or
  older for some of the inherited tests).

Ravencoin's original build notes for other systems are still in this folder
(for example [build-unix.md](build-unix.md)); they describe the same code, but
the commands above are the ones used for Nember's releases.
