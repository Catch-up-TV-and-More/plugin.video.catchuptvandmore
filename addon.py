# -*- coding: utf-8 -*-
# Copyright: (c) 2016, SylvainCecchetto
# GNU General Public License v2.0+ (see LICENSE.txt or https://www.gnu.org/licenses/gpl-2.0.txt)

# This file is part of Catch-up TV & More

import importlib
import sys

from codequick import run
from kodi_six import xbmc

from resources.lib.kodi_utils import get_kodi_version


def stop_before_live():
    """Stop the current video before opening a live channel (Android, Kodi < 22)

    Kodi 21 can reuse the previous MediaCodec decoder with the wrong parameters:
    the picture freezes while the sound goes on. Fixed in Kodi 22 (xbmc PR 30480).
    """
    if '/get_live_url' not in sys.argv[0] or get_kodi_version() >= 22:
        return
    player = xbmc.Player()
    if not xbmc.getCondVisibility('System.Platform.Android') or not player.isPlaying():
        return

    player.stop()
    monitor = xbmc.Monitor()
    for _ in range(20):  # wait 2 s at most
        if not player.isPlaying() or monitor.waitForAbort(0.1):
            break


def main():
    """Entry point function executed by Kodi for each menu of the addon"""

    stop_before_live()

    # Let CodeQuick check for functions to register and call
    # the correct function according to the Kodi URL
    exception = run()
    if isinstance(exception, Exception):
        main = importlib.import_module('resources.lib.main')
        main.error_handler(exception)
        sys.exit(1)


if __name__ == "__main__":
    main()
