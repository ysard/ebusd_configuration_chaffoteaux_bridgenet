#!/usr/bin/env python3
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
import dataclasses


def swap_endianness(addr):
    """From LE to BE or BE to LE"""
    return  ((addr & 0xff) << 8) | (addr >> 8)


@dataclasses.dataclass
class DGTO:
    domain: int
    genre: int
    type: int
    order: int
    code: int

    @classmethod
    def from_id(cls, code, le=False) -> DGTO:
        """Decode a Bridgenet/Ariston register into a DGTO

        For example, the raw code is casted into little-endian. Thus,
        0x6271 becomes 0x7162. Then split into D(4 bits) G(4 bits),
        plus 2 separated and reorganized nibbles (the MSB of O goes into the bit 0
        of T).

        :param code: Accepts without distinction:
            - an hex chain as seen on the bus (i.e. "6271", "0x6271")
            - an integer (decimal value of the same raw code, i.e. 25201)
        :key le: Specify if the given code is in little-endian.
            By default the bus transmits data in big-endian but the DGTO
            codes are in little-endian internally (default: False).
        """
        if isinstance(code, str):
            raw = int(code, 16)
        else:
            raw = int(code)
        if not 0 <= raw <= 0xFFFF:
            raise ValueError(f"out of 16 bits range: {code!r}")

        if not le:
            word = swap_endianness(raw)
        else:
            word = raw

        domain = word >> 12
        genre = (word >> 8) & 0xF
        t_nibble = (word >> 4) & 0xF
        order = ((t_nibble & 1) << 4) | (word & 0xF)
        type_ = t_nibble >> 1

        return DGTO(domain, genre, type_, order, raw)
