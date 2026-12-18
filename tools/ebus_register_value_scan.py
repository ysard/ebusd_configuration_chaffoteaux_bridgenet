#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (c) 2026 Ysard
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
"""Searching for eBUS Registers Using Successive Filtering

ebusctl command used:

    `ebusctl hex 3c200002<address>`

Expected response:

    <length byte><ignored byte><little-endian value>

Example:

    0301a0d0 -> 0xd0a0 -> 53408

The values are interpreted as unsigned integers.

Usage:

    ./ebus_register_value_scan.py --start 0x1000 --end 0x7000 --delay 0 2> errors.txt

Note:
    The script uses an internal database (registers_db.json) to:
        - avoid querying registers known to be non-functional
        - query multiple registers with a single command
    This reduces the query time by a factor of 4.
"""

import argparse
import json
import itertools as it

# import shlex
import subprocess
import sys
import time
from pathlib import Path
from struct import unpack

DEFAULT_EBUSCTL = "~/ebusd/src/tools/ebusctl"
DEFAULT_LOG = "register_value_scan.json"
DEFAULT_DB = "registers_db.json"

NOT_WANTED_REGISTERS = {"0291", "0391", "0491", "0591", "0691", "0791", "0081", "0082", "0083", "0084", "0085", "0086", "0087", "6197", "6297", "6397", "6497", "6597", "6697", "6797", "6071", "6072", "6073", "6074", "6075", "6076", "6077", "6171", "6172", "6173", "6174", "6175", "6176", "6177", "6271", "6272", "6273", "6274", "6275", "6276", "6277", "6371", "6372", "6373", "6374", "6375", "6376", "6377", "6471", "6472", "6473", "6474", "6475", "6476", "6477", "6571", "6572", "6573", "6574", "6575", "6576", "6577", "6671", "6672", "6673", "6674", "6675", "6676", "6677", "6771", "6772", "6773", "6774", "6775", "6776", "6777", "6971", "6972", "6973", "6974", "6975", "6976", "6977", "6a71", "6a72", "6a73", "6a74", "6a75", "6a76", "6a77", "6b71", "6b72", "6b73", "6b74", "6b75", "6b76", "6b77", "6c71", "6c72", "6c73", "6c74", "6c75", "6c76", "6c77", "c04b", "c079", "c07a", "c07b", "c07c", "c07d", "c07e", "c07f", "c279", "c27a", "c27b", "c27c", "c27d", "c27e", "c27f", "c679", "c67a", "c67b", "c67c", "c67d", "c67e", "c67f", "c979", "c97a", "c97b", "c97c", "c97d", "c97e", "c97f", "6810", "6910", "602b", "4013", "c028", "6126", "6147", "d746", "da46", "dc46", "de46", "0b20", "0f20", "0120", "0220", "0520", "d140", "50d9", "42d8", "7647", "7426", "7118", "7218", "7318", "7418", "7518", "7618", "7718", "0c19", "4bd1", "6047", "6d26", "6f10", "7526", "c528", "6226", "6426", "6bc0", "2b70", "6997", "6a97", "6b97", "6c97", "6d97", "6e97", "6f97", "7997", "7a97", "7b97", "7c97", "7d97", "7e97", "7f97", "0119", "0219", "0319", "0419", "0519", "0619", "0719", "0990", "0a90", "0b90", "0c90", "0d90", "0e90", "0f90"}

type Numeric = int | float



def parse_hex_output(
    output: str, formatter: str = None
) -> tuple[int, int] | tuple[tuple[int], int]:
    """Decode an ebusctl response and return the little-endian value

    Expected response format: `length byte, ignored byte, little-endian value`

    :Example:

    `03 01 aaff`: return 0xffaa

    .. warning:: For now only values of more than 1 byte are expected.
        Responses such as `0100` are not considered as valid registers.

    :param formatter: Speed-up the unpacking process
        if the structure of the data is known. Used for runs greater than 1.
    :return: One value or multiple values if the formatter specify them;
        + the number of data bytes processed.
    """
    compact = output.strip().lower()

    if formatter:
        raw = bytes.fromhex(compact)
        length, _bytemask, *values = unpack(formatter, raw)
        return values, length - 1

    if not compact or len(compact) % 2:
        raise ValueError(f"Invalid hexadecimal response: {output!r}")

    try:
        raw = bytes.fromhex(compact)
    except ValueError as exc:
        raise ValueError(f"Non-hexadecimal response: {output!r}") from exc

    if len(raw) < 3:
        raise ValueError(f"Response too short (invalid register?): {output!r}")

    length, _bytemask, *value_bytes = raw

    if length < 1:
        raise ValueError(f"Invalid data length: {length}")
    if len(raw) != length + 1:
        raise ValueError(
            f"Inconsistent length: length byte={length}, "
            f"but bytes received after length byte={len(raw) - 1}"
        )

    # Nb of values expected in the payload
    # bytemask = bytemask.bit_count()
    return int.from_bytes(value_bytes, byteorder="little", signed=False), length - 1


def read_registers(
    ebusctl: str,
    addresses: tuple[int],
    timeout: Numeric,
    db_registers=None,
) -> dict[int, int]:
    """Read addresses and return its integer value, or throw an exception

    ebusctl command used: `ebusctl hex 3c200002<address>`

    :return: Dictionary of addresses as keys, values as values.
    """
    # do not interrogate not working registers
    db_registers = db_registers or {}
    non_working_registers = {k for k, v in db_registers.items() if v is None}
    addresses = set(addresses) - non_working_registers

    if len(addresses & db_registers.keys()) != len(addresses):
        # not all addresses are known: fallback
        results = {}
        for addr in sorted(addresses):
            command = f"{ebusctl} hex 3c200002{addr:04x}"

            try:
                value, processed_bytes = parse_hex_output(ebus_cmd(command, timeout))
                results[addr] = value
                db_registers[addr] = processed_bytes
            except ValueError as exc:
                print(f"\n  Error {addr:04x}: {exc}", file=sys.stderr)
                db_registers[addr] = None
                # NOTE: handle global error counter; for now
                # the number of errors is deduced from the substraction
                # between the number of addresses passed and the number of values get.

        return results

    if not addresses:
        return {}

    # Query all addresses in the same command
    addresses = sorted(addresses)
    addresses_str = "".join([f"{addr:04x}" for addr in addresses])
    command = f"{ebusctl} hex 3c2000{len(addresses) * 2:02}{addresses_str}"

    formatters = {
        1: "B",
        2: "H",
        4: "L",
        8: "Q",
    }
    # Build unpack formatter from database knowledge
    # Always little-endian '<'
    formatter = "<BB" + "".join(
        [
            formatters.get(db_registers[addr], f"{db_registers[addr]}s")
            for addr in addresses
        ]
    )
    values, _ = parse_hex_output(ebus_cmd(command, timeout), formatter)
    return dict(zip(addresses, values))


def ebus_cmd(command: str, timeout: Numeric, retry: int = 3):
    """Execute an ebusctl command and return stdout"""
    # Retry loop to handle bus errors
    while retry:
        # Use shlex + shell=False
        # or NO shlex + shell=True
        # The overhead of the shell call appears to be negligible...
        result = subprocess.run(
            # shlex.split(command),
            command,
            shell=True,  # Added to resolve relative binary paths
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise RuntimeError(detail or f"ebusctl returned {result.returncode}")

        # Handle bus errors
        if any(
            i in result.stdout
            for i in (
                "ERR: SYN received",
                "ERR: no signal",
                "ERR: wrong symbol received",
                "ERR: read timeout",
                "ERR: arbitration lost",
            )
        ):
            retry -= 1
            continue
        break

    return result.stdout


def ask_bound(prompt: str) -> int:
    """Obtain numeric optional bounds from the user (dec or hex 0x...)"""
    while True:
        raw = input(prompt).strip()
        if not raw:
            return None
        try:
            return int(raw, 0)
        except ValueError:
            print("Invalid value. Use a decimal or hexadecimal integer (0x...).")


def ask_interval() -> tuple[int, int]:
    """Obtain numeric bounds from the user"""
    while True:
        low = ask_bound("  Lower Bound (Enter = None): ")
        high = ask_bound("  Upper Bound (Enter = None): ")
        if low is not None and high is not None and low > high:
            print("The lower bound must be less than or equal to the upper bound.")
            continue
        return low, high


def in_interval(value: int, bounds: tuple[int, int]) -> bool:
    """Return True if the value is in the given bounds or if no bound is set"""
    low, high = bounds
    return (low is None or value >= low) and (high is None or value <= high)


def ask_yes_no(prompt: str, default: bool = True):
    """Show a prompt and wait an answer from the user"""
    suffix = "[Y/n]" if default else "[y/N]"
    while True:
        answer = input(f"{prompt} {suffix} ").strip().lower()
        if not answer:
            return default
        if answer in ("y", "yes", "o", "oui"):
            return True
        if answer in ("n", "no", "non"):
            return False
        print("Incorrect answer!")


def save_snapshot(path: str, snapshot: dict, candidates: dict, pass_number: int):
    """Save the snapshot (not filtered) and candidates (filtered) into a JSON file

    .. note:: The file is edited inplace if already present.
    """
    payload = {
        "pass": pass_number,
        "candidates": {
            f"{address:04x}": value for address, value in sorted(candidates.items())
        },
        "snapshot": {
            f"{address:04x}": value for address, value in sorted(snapshot.items())
        },
    }

    data = []
    path = Path(path)

    # Check for an empty/new file
    if path.exists() and path.stat().st_size > 0:
        try:
            content = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(content, list):
                data = content
            else:
                raise ValueError("JSON: root is not a list!")
        except json.JSONDecodeError:
            # Blank file or spaces
            data = []

    data.append(payload)

    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def save_db_registers(data: dict[int, int], path: str = DEFAULT_DB):
    """Save addresses and expected bytes in their values to a JSON file

    :Example:

        {
            "0000": null,
            "0001": 1,
            ...
        }

    .. seealso:: :meth:`load_db_registers`
    """
    formatted_data = {f"{addr:04x}": v for addr, v in data.items()}
    Path(path).write_text(
        json.dumps(formatted_data, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def load_db_registers(path: str = DEFAULT_DB) -> dict[int, int]:
    """Load addresses and expected bytes in their values from a JSON file

    .. seealso:: :meth:`save_db_registers`
    """
    formatted_data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {int(addr, 16): v for addr, v in formatted_data.items()}


def scan_range(
    start: int,
    end: int,
    ebusctl: str,
    skip_registers: set,
    delay: Numeric,
    timeout: Numeric,
    previous=None,
) -> tuple[dict, int]:
    """Read the entire range (or the addresses specified in `previous`)"""
    addresses = previous if previous is not None else range(start, end + 1)
    values = {}
    errors = 0
    total = len(addresses)

    not_wanted_registers = {
        int(addr, 16) for addr in skip_registers | NOT_WANTED_REGISTERS
    }
    addresses = sorted(set(addresses) - not_wanted_registers)

    # NOTE: for now placed here... reloaded before each run, written after
    db_registers = load_db_registers()

    chunk_size = 4
    for index, addresses in enumerate(it.batched(addresses, chunk_size), 1):
        try:
            tmp_values = read_registers(ebusctl, addresses, timeout, db_registers)
            values |= tmp_values
            # Yes it's hacky; see note in read_registers()
            errors += len(addresses) - len(tmp_values)
        except (RuntimeError, ValueError, subprocess.SubprocessError, OSError) as exc:
            errors += 1
            fmt_addr = ",".join(f"{addr:04x}" for addr in addresses)
            print(f"\n  Error {fmt_addr}: {exc}", file=sys.stderr)

        # Show progression
        if index == total or index % 5 == 0:
            addresses_processed = min(total, index * chunk_size)
            percent = 100 * addresses_processed / total if total else 100
            print(
                f"\rReading: {addresses_processed}/{total} ({percent:5.1f} %) "
                f"- valid: {len(values)} - errors/invalid: {errors}",
                end="",
                flush=True,
            )

        if delay:
            time.sleep(delay)

        # print(db_registers, len(db_registers))

    save_db_registers(db_registers)

    print()
    return values, errors


def search_loop(log, *scan_params):
    """Iterative runs to identify the registers containing the values being searched for
    or that have simply been modified

    :param scan_params: Params expected by :meth:`scan_range`.
        i.e. `start, end, ebusctl, skip_registers, delay, timeout`.
    """

    print("Run 1: Define the desired initial values.")
    print("Tip: to search values equal to zero, enter 0 and 0.")
    initial_bounds = ask_interval()

    snapshot, errors = scan_range(*scan_params)
    candidates = {
        address: value
        for address, value in snapshot.items()
        if in_interval(value, initial_bounds)
    }
    pass_number = 1
    save_snapshot(log, snapshot, candidates, pass_number)
    print(f"Run 1: {len(candidates)} candidate(s), {errors} error(s).")
    print(f"Saved state in {log}.")

    while candidates:
        print(f"\nRun {pass_number + 1}: {len(candidates)} candidate(s) to re-read.")
        changed = ask_yes_no("Look for the registers whose values have changed?")
        bounds = None
        if changed:
            print("Range of the new value to search for (optional):")
            bounds = ask_interval()

        if not ask_yes_no("Launch with these settings ?"):
            continue

        current, errors = scan_range(*scan_params, previous=candidates)

        # Prune the candidates
        filtered = {}
        for address, value in current.items():
            old_value = candidates[address]
            is_changed = value != old_value
            if is_changed != changed:
                continue
            if bounds is not None and not in_interval(value, bounds):
                continue
            filtered[address] = value

        pass_number += 1
        snapshot = current
        candidates = filtered
        save_snapshot(log, snapshot, candidates, pass_number)

        print(f"Run {pass_number}: {len(candidates)} candidate(s) kept, {errors} error(s).")

        if candidates:
            print("Candidates (address: decimal / hex value) :")
            for address, value in sorted(candidates.items()):
                width = max(2, (value.bit_length() + 7) // 8) * 2
                print(f"  {address:04x}: {value} / 0x{value:0{width}x}")
        else:
            print("No remaining candidates.")
        print(f"Saved state in {log}.")

        if not candidates:
            break
        if not ask_yes_no("Make another run?"):
            break

    print("\nSearch ended.")
    print(f"{len(candidates)} final candidate(s).")
    print(f"Results saved in: {log}")


def load_registers(path: str) -> set:
    """Get a set of registers stored in a text file (one per line)"""
    if path is None:
        return set()

    path = Path(path)

    # Check for an empty/new file
    if not path.exists():
        print(f"File <{path}> could not be loaded!", file=sys.stderr)
        return set()

    registers = set(path.read_text(encoding="utf-8").split())
    print(f"{len(registers)} registers loaded.")
    return registers


def main():
    """Entry point"""
    parser = argparse.ArgumentParser(
        description="Searching for eBUS Registers Using Successive Filtering.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--start",
        type=lambda x: int(x, 0),
        default=0x0000,
        help="First address included. The limits are inclusive. "
        "Decimal integers or hex values are accepted (default:  0x%(default)04x)",
    )
    parser.add_argument(
        "--end",
        type=lambda x: int(x, 0),
        default=0x01ff,
        help="Last address included. The limits are inclusive. "
        "Decimal integers or hex values are accepted (default:  0x%(default)04x)",
    )
    parser.add_argument(
        "--ebusctl", default=DEFAULT_EBUSCTL, help="Path to the ebusctl binary"
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0,
        help="Pause between two readings, in seconds",
    )
    parser.add_argument(
        "--timeout", type=float, default=5.0, help="Read timeout, in seconds"
    )
    parser.add_argument("--log", default=DEFAULT_LOG, help="JSON save state")
    parser.add_argument(
        "--skip",
        default=None,
        help="File with 1 register per line. These registers will not be interrogated.",
    )
    args = parser.parse_args()

    if not 0 <= args.start <= args.end <= 0xffff:
        parser.error("The range must be within 0 <= start <= end <= 0xffff.")
    if args.delay < 0 or args.timeout <= 0:
        parser.error(
            "--delay must be positive or zero, and --timeout must be strictly positive."
        )

    print("Searching for eBUS Registers Using Successive Filtering.")
    print(
        f"  Range of addresses: 0x{args.start:04x} à 0x{args.end:04x} "
        f"(tot: {args.end - args.start + 1})"
    )
    print(f"  ebusctl path: {args.ebusctl}")

    skip_registers = load_registers(args.skip)
    print()

    search_loop(
        args.log,
        args.start,
        args.end,
        args.ebusctl,
        skip_registers,
        args.delay,
        args.timeout
    )


if __name__ == "__main__":
    main()
