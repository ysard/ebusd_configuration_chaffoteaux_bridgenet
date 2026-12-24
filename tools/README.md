## Tools

List:
    
- [Bruteforce the errors to discover their corresponding codes](#bruteforce-the-errors-to-discover-their-corresponding-codes)
- [Finding registers](#finding-registers)
- [Finding registers (RW)](#finding-registers-rw)
- [Register map](#register-map)


### Bruteforce the errors to discover their corresponding codes

Just use the interactive script [here](bruteforce_errors.py).
It can be adapted with the displayed expected codes from the boiler documentation.
Feel free to modify the settings of the script (i.e. the variables
EBUSCTL_BIN_PATH, LOG_FILE, EXPECTED_ERRORS).

Every boiler owner should run this program to obtain the error codes for your equipment.
These are quite specific, and this procedure remains necessary until a database is built up.

* Installation:

    $ pip install --user (--break-system-packages) argparse  colorama

    Use --break-system-packages if you know what you are doing
    and not working inside a virtual env.

* Usage:

```shell
$ ./bruteforce_errors.py -h
usage: bruteforce_errors.py [-h] {find_errors,analysis} ...

options:
-h, --help              show this help message and exit

subcommands:
{find_errors,analysis}
    find_errors         Broadcast errors & waits for the user to enter the
                        code displayed on the boiler. Results are stored in
                        the log file defined in LOG_FILE. User can skip the
                        current code or quit at any time. Each error code is
                        reset before the next test. If the reset is not
                        effective, a bus reset can be triggered.
    analysis            Display missing & extra codes vs the expected ones
                        defined in EXPECTED_ERRORS ; Output mapped errors for
                        ebusd config file : _templates.csv.
```
```shell
$ ./bruteforce_errors.py find_errors -h
usage: bruteforce_errors.py find_errors [-h] [-s START] [-e END]

options:
  -h, --help            show this help message and exit
  -s START, --start START
                        Start value for code search (0 <= val <= 255) (default: 0)
  -e END, --end END     End value for code search (0 <= val <= 255) (default: 128)
```

For example, to analyze the results of a boiler interrogation:
```
$ ./bruteforce_errors.py analysis
Missing codes:
 ['302', '305', '307', '411', '412', '413']
Excess codes:
 ['---', '102', '109', '111', '120', '121', ...]
CSV template string:
 0=101;1=102;2=1P1;3=1P2;4=1P3;5=104;6=107;7=1P4;8=1P4;...
```

Missing codes, are expected codes from your user manual but not found/functional ;
excess codes are codes that are not in the user manual but are supported by the hardware.

The CSV template string can be used as it is in the ebusd config file (`_templates.csv`).


### Finding registers

> [!TIP]
> Very powerful read-only script. Scan once, profit later.
> Search all modified values between runs, with or without knowing the value you are searching.

Use the interactive script [here](ebus_register_value_scan.py).

This a read-only and generic version that allows to:

- Search for exact values
- Read-only, no writes (`2000` commands only)
- Search for changed values
- Scan selected ranges
- The script uses an internal database (registers_db.json) to:
    - avoid querying registers known to be non-functional
    - query multiple registers with a single command (4 max to avoid bus monopolization)
    - reduce the query time by a factor of 4

It takes 140 ms per register during the first run, so it takes less than 3 hours for all 65,536 registers.
Subsequent runs on the same values will take a maximum of 30 minutes.

```
usage: register_scan.py [-h] [--start START] [--end END] [--ebusctl EBUSCTL] [--delay DELAY] [--timeout TIMEOUT] [--log LOG] [--skip SKIP]

Searching for eBUS Registers Using Successive Filtering.

options:
  -h, --help         show this help message and exit
  --start START      First address included. The limits are inclusive. Decimal integers or hex values are accepted (default: 0x0000)
  --end END          Last address included. The limits are inclusive. Decimal integers or hex values are accepted (default: 0x01ff)
  --ebusctl EBUSCTL  Path to the ebusctl binary (default: ~/ebusd/src/tools/ebusctl)
  --delay DELAY      Pause between two readings, in seconds (default: 0)
  --timeout TIMEOUT  Read timeout, in seconds (default: 5.0)
  --log LOG          JSON save state (default: register_value_scan.json)
  --skip SKIP        File with 1 register per line. These registers will not be interrogated. (default: None)
  --reuse            Reuse the snapshot of the first pass of the previous run. This allows to skip the rescan of all working registers. (default: False)
```

Example:
<details>

```shell
./register_scan.py --start 0 --end 0x12 --delay 0
Searching for eBUS Registers Using Successive Filtering.
  Range of addresses : 0x0000 à 0x0012 (tot: 19)
  ebusctl path: ~/ebusd/src/tools/ebusctl

Run 1: Define the desired initial values.
Tip : to search values equal to zero, enter 0 and 0.
  Lower Bound (Enter = None) : 0
  Upper Bound (Enter = None) : 0
  Error 0000: Response too short : '0100\n\n'
  Error 0002: Response too short : '0100\n\n'
  Error 0004: Response too short : '0100\n\n'
  Error 0005: Response too short : '0100\n\n'
  Error 0006: Response too short : '0100\n\n'
  Error 0007: Response too short : '0100\n\n'
  Error 0008: Response too short : '0100\n\n'
  Error 000a: Response too short : '0100\n\n'
  Error 000c: Response too short : '0100\n\n'
  Error 000d: Response too short : '0100\n\n'
  Error 000e: Response too short : '0100\n\n'
  Error 000f: Response too short : '0100\n\n'
  Error 0010: Response too short : '0100\n\n'
  Error 0012: Response too short : '0100\n\n'
Reading : 19/19 (100.0 %) - valid : 5 - errors : 14
Run 1 : 5 candidate(s), 14 error(s).
Saved state in register_value_scan.json.

Run 2 : 5 candidate(s) to re-read.
Look for the registers whose values have changed? [Y/n]
Range of the new value to search for (optional):
  Lower Bound (Enter = None) :
  Upper Bound (Enter = None) :
Launch with these settings ? [Y/n]
Reading : 5/5 (100.0 %) - valid : 5 - errors : 0
Run 2 : 1 candidate(s) kept, 0 error(s).
Candidates (address : decimal / hex value) :
  0011 : 1 / 0x0001
Saved state in register_value_scan.json.
Make another run? [Y/n] n

Search ended.
1 final candidate(s).
Results saved in: register_value_scan.json
```

</details>


### Finding registers (RW)

> [!TIP]
> A little deprecated but still useful if you want to do things manually
> and if you are expecting a reaction from the boiler after writing a register.

Use the interactive script [here](bruteforce_registers.py).
**Take the time to read the comments and adapt the script to your needs!**


If you're looking for a register that manages an option you can read/modify
on your boiler control panel, then this script is for you.

Like *Cheat Engine*, by successive iterations and pruning, you'll be able to identify the register.

The script is mainly made to search for registers like the very important `1919`,
which is used to switch the boiler ON/OFF from a thermostat for the Mira C Green boiler.

This register seems to be sent only by an eBus thermostat
and it stays at 0 without it.
The boiler doesn't broadcast its status.

People without "smart" thermostat (i.e. people that only have a thermostat with
dry contact connected to the TA1 pins of the boiler's motherboard)
can't guess the register without such a bruteforce script.


General process:

- With some "read" iterations you will find registers that have changed
(ex: Those that have a value of 0 when the boiler is off, and that have
a value of 1 when it's on). The script can be modified to adopt another behaviour.

- Then, "write" tests can be started. Multiple registers are tested
until the boiler responds. The interactive script will help you to find the
unique triggering register.


Installation:

    $ pip install --user (--break-system-packages) colorama

Use --break-system-packages if you know what you are doing
and not working inside a virtual env.


### Register map

Using the [register_map script](register_map.py),
you can map the entire address space onto a diagram and display the status
of the registers (known, valid, invalid, etc.) or their category (DHW, boiler, etc.).

Here is the result: We can clearly see patterns—some of which are symmetrical!

![](assets/register_map_patterns.webp)

The location of the third alias for the hot water flow is easy to guess, as is the
DHW comfort mode with three registers that change simultaneously:

![](assets/register_map_analysis.webp)

```
~/ebusd/src/tools/ebusctl hex 3c 2000 06 a012 c012 e012
~/ebusd/src/tools/ebusctl hex 3c 2000 06 c028 a028 e028
```

All of this significantly reduces the search space for new IDs and may also make
it possible to predict the location of the IDs being searched for.

Usage:

    $ ./register_map.py registers_db.json mira_c_green.csv

Note: The file `registers_db.json` is produced after a scan with `ebus_register_value_scan.py`.
