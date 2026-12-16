# -*- coding: utf-8 -*-
# Copyright: (c) 2020, SylvainCecchetto, wwark
# GNU General Public License v2.0+ (see LICENSE.txt or https://www.gnu.org/licenses/gpl-2.0.txt)

# This file is part of Catch-up TV & More

from kodi_six import xbmc, xbmcaddon


def autorun_addon():
    if xbmcaddon.Addon().getSetting("auto_run") == "true":
        xbmc.executebuiltin('RunAddon(plugin.video.catchuptvandmore)')
    return


def repair_iptv_simple():
    """Point IPTV Simple Client to the IPTV Manager playlist again if it lost its configuration
    (IPTV Simple updates can reset it). Nothing is done when the configuration is fine."""
    addon = xbmcaddon.Addon()
    if addon.getSetting("iptv.enabled") != "true" or addon.getSetting("iptv.autoconfigure") == "false":
        return
    if not xbmc.getCondVisibility('System.HasAddon(service.iptv.manager)'):
        return
    xbmc.executebuiltin(
        'RunPlugin(plugin://plugin.video.catchuptvandmore/resources/lib/iptvmanager/repair_iptv_simple/)')


autorun_addon()
repair_iptv_simple()
