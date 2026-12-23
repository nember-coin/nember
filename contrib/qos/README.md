> **Original Ravencoin document, kept unchanged.** For Nember see the
> [README](https://github.com/nember-coin/nember#readme),
> [build guide](https://github.com/nember-coin/nember/blob/main/doc/build-nember.md)
> and [nember.org/docs](https://nember.org/docs/).

### QoS (Quality of service) ###

This is a Linux bash script that will set up tc to limit the outgoing bandwidth for connections to the Raven network. It limits outbound TCP traffic with a source or destination port of 8767, but not if the destination IP is within a LAN.

This means one can have an always-on ravend instance running, and another local ravend/raven-qt instance which connects to this node and receives blocks from it.
