# Repeated custom anchors

The slug without the suffix skips taken numbers too:

## Setup 1

## Setup {#first}

## Setup {#second}

[Without suffix](#setup), [second](#setup-2)
[GitHub](#setup-first), [second](#setup-second)

[None](#setup-3)

In most renderers that support custom anchors, they are taken for later headings:

## On Linux {#linux}

## Linux

[GitHub](#on-linux-linux), [second](#linux)
[Custom](#on-linux), [second](#linux-1)

No renderer gives this number:

[None](#linux-2)

GitHub's slug and the one without a suffix do not count as repeats of each other:

## Usage API {#web}

## Usage {#api}

[None](#usage-api-1)

A custom anchor equal to the slug of its own heading is not a repeat:

## Network {#network}

[None](#network-1)
