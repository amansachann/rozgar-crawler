"""Microsoft: apply.careers.microsoft.com /api/pcsx/search (Eightfold).

Behind bot protection: from some networks it answers 429 or a block page. That is
reported through health (and a 429 pauses it for an hour); it never crashes the run.
"""
from __future__ import annotations

from .. import eightfold


async def fetch(client, target):
    return await eightfold.fetch(client, target.company, target.params["url"], pages=1)
