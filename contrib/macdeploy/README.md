> **Original Ravencoin document, kept with small changes.** For Nember see the
> [README](https://github.com/nember-coin/nember#readme),
> [build guide](https://github.com/nember-coin/nember/blob/main/doc/build-nember.md)
> and [nember.org/docs](https://nember.org/docs/).

### MacDeploy ###

For Snow Leopard (which uses [Python 2.6](http://www.python.org/download/releases/2.6/)), you will need the param_parser package:
	
	sudo easy_install argparse

This script should not be run manually, instead, after building as usual:

	make deploy

During the process, the disk image window will pop up briefly where the fancy
settings are applied. This is normal, please do not interfere.

When finished, it will produce `Nember-Core.dmg`.

