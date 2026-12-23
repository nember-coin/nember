> **Original Ravencoin document, kept unchanged.** For Nember see the
> [README](https://github.com/nember-coin/nember#readme),
> [build guide](https://github.com/nember-coin/nember/blob/main/doc/build-nember.md)
> and [nember.org/docs](https://nember.org/docs/).

### TestGen ###

Utilities to generate test vectors for the data-driven Raven tests.

Usage: 

    gen_base58_test_vectors.py valid 50 > ../../src/test/data/base58_keys_valid.json
    gen_base58_test_vectors.py invalid 50 > ../../src/test/data/base58_keys_invalid.json