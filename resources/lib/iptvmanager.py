# -*- coding: utf-8 -*-
# Copyright: (c) 2016-2021, Team Catch-up TV & More
# GNU General Public License v2.0+ (see LICENSE.txt or https://www.gnu.org/licenses/gpl-2.0.txt)

# This file is part of Catch-up TV & More

from __future__ import unicode_literals

import glob
import importlib
import json
import os
import shutil
import socket
import xml.etree.ElementTree as ET

from codequick import Script, utils
from kodi_six import xbmc, xbmcaddon, xbmcgui, xbmcvfs
from resources.lib.addon_utils import get_item_label, get_item_media_path

try:
    from urllib.parse import urlencode
except ImportError:
    from urllib import urlencode

PLUGIN_KODI_PATH = "plugin://plugin.video.catchuptvandmore"

# Json file that keeps user settings concerning Kodi Live TV integration made by IPTV Manager
TV_INTEGRATION_SETTINGS_FP = os.path.join(Script.get_info('profile'), "tv_integration_settings.json")


# Utility functions to deal with user tv integration settings

def get_tv_integration_settings():
    """Get tv integration settings dict from json file

    Returns:
        dict: Tv integration settings
    """
    try:
        with open(TV_INTEGRATION_SETTINGS_FP) as f:
            settings = json.load(f)
    except Exception:
        settings = {}
    if 'enabled_channels' not in settings:
        settings['enabled_channels'] = {}
    return settings


def save_tv_integration_settings(j):
    """Save tv integration settings dict in json file

    Args:
        j (dict): Tv integration dict to save
    """
    try:
        with open(TV_INTEGRATION_SETTINGS_FP, 'w') as f:
            json.dump(j, f, indent=4)
    except Exception as e:
        Script.notify(
            Script.localize(30270),
            Script.localize(30276))
        Script.log('Failed to save TV integration settings (%s)', e, lvl=Script.ERROR)


# Settings callback functions

def get_all_live_tv_channels():
    """Explore each live_tv skeleton files to retrieve all sorted live tv channels.
    The live channels of each internet provider are then added to the list.

    Returns:
        list: Format: (group_id, group_label, group_infos, [channels]),
                      Channel format: (channel_order, channel_id, channel_label, channel_infos, lang)
    """

    # Live channels of each country
    country_channels = []
    live_tv_dict = importlib.import_module('resources.lib.skeletons.live_tv').menu
    for country_id, country_infos in live_tv_dict.items():
        channels = []
        channels_dict = importlib.import_module('resources.lib.skeletons.' + country_id).menu
        for channel_id, channel_infos in list(channels_dict.items()):
            # If this channel is disabled --> ignore this channel
            if not channel_infos.get('enabled', False):
                continue
            # If this channel is a folder (e.g. multi live) --> ignore this channel
            if 'resolver' not in channel_infos:
                continue
            # Check if this channel has multiple language
            if 'available_languages' in channel_infos:
                for lang in channel_infos['available_languages']:
                    label = '{} ({})'.format(get_item_label(channel_id, channel_infos, append_selected_lang=False), lang)
                    channels.append((channel_infos['order'], channel_id, label, channel_infos, lang))
            else:
                channels.append((channel_infos['order'], channel_id, get_item_label(channel_id, channel_infos), channel_infos, None))
        channels = sorted(channels, key=lambda x: x[0])
        country_channels.append((country_id, get_item_label(country_id, country_infos), country_infos, channels))
    group_channels = sorted(country_channels, key=lambda x: x[1])

    # Live channels of each internet provider
    provider_channels = []
    providers_dict = importlib.import_module('resources.lib.skeletons.providers').menu
    for provider_id, provider_infos in providers_dict.items():
        channels = []
        # If a function is defined to retrieve a dynamic list of channels for that folder
        if 'list_channels_function' in provider_infos:
            module_name, function_name = provider_infos['list_channels_function'].split(':')
            module = importlib.import_module(module_name)
            for ch_infos in getattr(module, function_name)():
                channels.append((ch_infos['order'], ch_infos['id'], ch_infos['label'], ch_infos, None))
        channels = sorted(channels, key=lambda x: x[0])
        provider_channels.append((provider_id + '_live', get_item_label(provider_id, provider_infos), provider_infos, channels))
    group_channels.extend(sorted(provider_channels, key=lambda x: x[1]))

    return group_channels


@Script.register
def select_channels(plugin):
    """Callback function of 'Select channels to enable' setting button

    Args:
        plugin (codequick.script.Script)
    """

    # Grab all live TV channels
    group_channels = get_all_live_tv_channels()

    # Grab current user settings
    tv_integration_settings = get_tv_integration_settings()

    # Build the multi-select dialog
    options = []
    preselect = []
    selected_channels_map = []
    cnt = 0
    for (group_id, group_label, group_infos, channels) in group_channels:
        if group_id not in tv_integration_settings['enabled_channels']:
            tv_integration_settings['enabled_channels'][group_id] = {}

        for (channel_order, channel_id, channel_label, channel_infos, lang) in channels:
            channel_key = channel_id if not lang else channel_id + ' ' + lang
            if channel_key not in tv_integration_settings['enabled_channels'][group_id]:
                tv_integration_settings['enabled_channels'][group_id][channel_key] = {'enabled': False}

            label = group_label + ' - ' + channel_label
            options.append(label)
            selected_channels_map.append((group_id, channel_key))
            if tv_integration_settings['enabled_channels'][group_id][channel_key]['enabled']:
                preselect.append(cnt)
            cnt += 1

    # Show multi-select dialog
    dialog = xbmcgui.Dialog()
    selected_channels = dialog.multiselect(Script.localize(30277), options, preselect=preselect)

    if selected_channels is None:
        return

    # By default, disable all channels in the setting file
    for group_id in tv_integration_settings['enabled_channels'].keys():
        for channel_key in tv_integration_settings['enabled_channels'][group_id].keys():
            tv_integration_settings['enabled_channels'][group_id][channel_key]['enabled'] = False

    # Apply user selection and save settings
    for selected_channel in selected_channels:
        (group_id, channel_key) = selected_channels_map[selected_channel]
        tv_integration_settings['enabled_channels'][group_id][channel_key]['enabled'] = True

    save_tv_integration_settings(tv_integration_settings)


# IPTV Simple Client configuration
#
# IPTV Manager cannot configure IPTV Simple Client since IPTV Simple 20.8: the settings
# moved to one file per instance (instance-settings-<n>.xml), which
# xbmcaddon.Addon().setSetting() does not reach, so the playlist and EPG paths stay
# empty and the PVR manager never finishes starting. Updates of IPTV Simple can also
# reset this configuration. The service repairs it at Kodi startup.
#
# The storage format is detected from the files on disk, not from the Kodi version,
# because Kodi 20 shipped IPTV Simple versions with and without instances.

IPTV_SIMPLE_ID = 'pvr.iptvsimple'
IPTV_MANAGER_DATA = 'special://profile/addon_data/service.iptv.manager/'
IPTV_SIMPLE_SETTINGS = (
    # 'Remote path' accepts special:// paths, which resolve on every platform
    # (the Android data folder cannot be browsed from the settings dialog)
    ('m3uPathType', '1'),
    ('m3uUrl', IPTV_MANAGER_DATA + 'playlist.m3u8'),
    ('epgPathType', '1'),
    ('epgUrl', IPTV_MANAGER_DATA + 'epg.xml'),
    ('catchupEnabled', 'true'),
)
# Window property preventing two repairs at the same time
IPTV_SIMPLE_LOCK = 'plugin.video.catchuptvandmore.iptvsimple_repairing'
# Notification title: short, Kodi notifications only show about 25 characters
IPTV_SIMPLE_NAME = 'IPTV Simple Client'


def _jsonrpc(method, params):
    request = {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}
    try:
        return json.loads(xbmc.executeJSONRPC(json.dumps(request))).get('result')
    except Exception as e:
        Script.log('JSON-RPC %s failed (%s)', method, e, lvl=Script.ERROR)
        return None


def _set_iptv_simple_enabled(enabled):
    return _jsonrpc('Addons.SetAddonEnabled', {'addonid': IPTV_SIMPLE_ID, 'enabled': enabled}) == 'OK'


def _is_pvr_available():
    result = _jsonrpc('PVR.GetProperties', {'properties': ['available']}) or {}
    return bool(result.get('available'))


def _has_tv_channels():
    result = _jsonrpc('PVR.GetChannels', {'channelgroupid': 'alltv', 'limits': {'start': 0, 'end': 1}}) or {}
    return result.get('limits', {}).get('total', 0) > 0


def _has_iptv_manager_playlist():
    playlist = xbmcvfs.translatePath(IPTV_MANAGER_DATA + 'playlist.m3u8')
    return os.path.isfile(playlist) and os.path.getsize(playlist) > 0


def _wait_for(condition, timeout):
    """Wait until condition() is true, at most timeout seconds (False if Kodi is exiting)"""
    monitor = xbmc.Monitor()
    for _ in range(timeout * 2):
        if condition():
            return True
        if monitor.waitForAbort(0.5):
            return False
    return condition()


def _iptv_simple_instance_files():
    profile = xbmcvfs.translatePath('special://profile/addon_data/{}/'.format(IPTV_SIMPLE_ID))
    return sorted(glob.glob(os.path.join(profile, 'instance-settings-*.xml')))


def _instance_playlist(settings_file):
    """Return the playlist of an IPTV Simple instance, None if its file cannot be read"""
    try:
        root = ET.parse(settings_file).getroot()
    except Exception as e:
        Script.log('Cannot read %s (%s)', settings_file, e, lvl=Script.ERROR)
        return None
    return ''.join(
        (node.text or '').strip() for node in root.findall('setting')
        if node.get('id') in ('m3uPath', 'm3uUrl'))


def _write_instance_settings(settings_file):
    """Write the IPTV Manager settings in an IPTV Simple instance file, keeping a backup of it"""
    tree = ET.parse(settings_file)
    root = tree.getroot()
    for setting_id, value in IPTV_SIMPLE_SETTINGS:
        node = root.find("setting[@id='{}']".format(setting_id))
        if node is None:
            # Unknown to this IPTV Simple version: worth a look if no channel loads
            Script.log('IPTV Simple setting %s not found in %s', setting_id, settings_file, lvl=Script.WARNING)
            node = ET.SubElement(root, 'setting', {'id': setting_id})
        node.attrib.pop('default', None)
        node.text = value
    backup_file = settings_file + '.catchuptvandmore.bak'
    if not os.path.exists(backup_file):
        shutil.copyfile(settings_file, backup_file)
    # Write then rename, so that Kodi never reads a half-written file
    tmp_file = settings_file + '.tmp'
    tree.write(tmp_file, encoding='utf-8')
    os.replace(tmp_file, settings_file)


def _write_legacy_settings(addon):
    """IPTV Simple versions without instances keep a single settings.xml file"""
    for setting_id, value in IPTV_SIMPLE_SETTINGS:
        try:
            addon.setSetting(setting_id, value)
        except Exception as e:
            Script.log('IPTV Simple setting %s not set (%s)', setting_id, e, lvl=Script.WARNING)


def _restart_iptv_simple(write_settings=None):
    """Disable IPTV Simple, wait for the PVR manager to stop, apply write_settings, enable it again.

    Enabling it again before the previous client is fully destroyed leaves the PVR manager stopped,
    hence the waits. IPTV Simple is enabled again whatever happens.
    """
    _set_iptv_simple_enabled(False)
    try:
        _wait_for(lambda: not _is_pvr_available(), 15)
        xbmc.Monitor().waitForAbort(3)
        if write_settings:
            write_settings()
    finally:
        _set_iptv_simple_enabled(True)
    return _wait_for(_is_pvr_available, 60)


def _repair_iptv_simple():
    """Point the IPTV Simple instances without playlist to the IPTV Manager one.

    Instances using a playlist, whatever it is, are left untouched. An IPTV Simple add-on without
    playlist is enabled too: the IPTV Manager setup can leave it disabled when it fails.

    Returns:
        bool: True if repaired, False if the repair failed, None if there was nothing to do
    """
    if not xbmc.getCondVisibility('System.HasAddon({})'.format(IPTV_SIMPLE_ID)):
        return None
    if xbmc.getCondVisibility('Pvr.IsPlayingTv') or xbmc.getCondVisibility('Pvr.IsPlayingRadio'):
        # Don't interrupt what the user is watching, it will be done next time
        return None

    instance_files = _iptv_simple_instance_files()
    if instance_files:
        targets = [f for f in instance_files if _instance_playlist(f) == '']

        def write_settings():
            for settings_file in targets:
                _write_instance_settings(settings_file)
    else:
        try:
            addon = xbmcaddon.Addon(IPTV_SIMPLE_ID)
        except Exception:
            # Disabled add-on: its legacy settings cannot be read
            return None
        playlist = (addon.getSetting('m3uPath') + addon.getSetting('m3uUrl')).strip()
        targets = [] if playlist else [IPTV_SIMPLE_ID]
        write_settings = None
        if targets:
            # Written while the add-on is enabled, before the restart
            _write_legacy_settings(addon)

    if not targets:
        return None

    Script.log('Repairing IPTV Simple Client configuration for IPTV Manager: %s', targets, lvl=Script.INFO)
    Script.notify(IPTV_SIMPLE_NAME, Script.localize(30278), display_time=5000)

    repaired = _restart_iptv_simple(write_settings) or _restart_iptv_simple()
    if repaired and _has_iptv_manager_playlist():
        # The settings may have been ignored by a newer IPTV Simple version
        repaired = _wait_for(_has_tv_channels, 15)
    if not repaired:
        Script.log('IPTV Simple Client does not load the IPTV Manager playlist', lvl=Script.ERROR)
    return repaired


@Script.register
def repair_iptv_simple(plugin):
    """Called by the service at Kodi startup: repair the IPTV Simple Client configuration
    if it lost the IPTV Manager playlist, silently when there is nothing to do.

    Args:
        plugin (codequick.script.Script)
    """
    window = xbmcgui.Window(10000)
    if window.getProperty(IPTV_SIMPLE_LOCK):
        return
    window.setProperty(IPTV_SIMPLE_LOCK, 'true')
    try:
        repaired = _repair_iptv_simple()
    except Exception as e:
        Script.log('IPTV Simple Client repair failed (%s)', e, lvl=Script.ERROR)
        repaired = False
    finally:
        window.clearProperty(IPTV_SIMPLE_LOCK)

    if repaired:
        Script.notify(IPTV_SIMPLE_NAME, Script.localize(30279), display_time=10000)
    elif repaired is False:
        Script.notify(IPTV_SIMPLE_NAME, Script.localize(30280), display_time=10000)


# Interface to IPTV Manager

class IPTVManager:
    def __init__(self, port):
        """Initialize IPTV Manager object"""
        self.port = port

    def via_socket(func):
        """Send the output of the wrapped function to socket"""

        def send(self):
            """Decorator to send over a socket"""
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.connect(('127.0.0.1', self.port))
            try:
                sock.sendall(json.dumps(func(self)).encode())
            finally:
                sock.close()

        return send

    @via_socket
    def send_channels(self):
        """Return JSON-STREAMS formatted python datastructure to IPTV Manager"""
        channels_list = []

        # Grab all live TV channels
        group_channels = get_all_live_tv_channels()

        # Grab current user settings
        tv_integration_settings = get_tv_integration_settings()

        for (group_id, group_label, group_infos, channels) in group_channels:
            for (channel_order, channel_id, channel_label, channel_infos, lang) in channels:
                channel_key = channel_id if not lang else channel_id + ' ' + lang
                if not tv_integration_settings['enabled_channels'].get(group_id, {}).get(channel_key, {}).get('enabled', False):
                    continue

                json_stream = {}
                json_stream['name'] = channel_label
                resolver = channel_infos['resolver'].replace(':', '/')
                params = {
                    'item_id': channel_id
                }
                if lang:
                    params['language'] = lang
                    lang_infos = channel_infos['available_languages'][lang]
                    json_stream['id'] = lang_infos.get('xmltv_id')
                    json_stream['preset'] = lang_infos.get('m3u_order')
                else:
                    json_stream['id'] = channel_infos.get('xmltv_id')
                    json_stream['preset'] = channel_infos.get('m3u_order')

                # It seems that in Python 2 urlencode doesn't deal well with unicode data
                # (see https://stackoverflow.com/a/3121311)
                for k, v in params.items():
                    params[k] = utils.ensure_native_str(v)

                json_stream['stream'] = utils.ensure_native_str(PLUGIN_KODI_PATH + resolver + '/?') + urlencode(params)
                json_stream['logo'] = get_item_media_path(channel_infos['thumb'])

                channels_list.append(json_stream)

        return dict(version=1, streams=channels_list)

    @via_socket
    def send_epg(self):
        """Return JSON-EPG formatted python data structure to IPTV Manager"""
        from resources.lib.xmltv import grab_programmes

        epg_channels = {}

        # Grab all live TV channels
        group_channels = get_all_live_tv_channels()

        # Grab current user settings
        tv_integration_settings = get_tv_integration_settings()

        group_tv_guides = {}

        xmltv_ids_to_keep = []

        # Iterate over each group and enabled channels to grab needed programmes
        for (group_id, group_label, group_infos, channels) in group_channels:
            for (channel_order, channel_id, channel_label, channel_infos, lang) in channels:
                channel_key = channel_id if not lang else channel_id + ' ' + lang
                if not tv_integration_settings['enabled_channels'].get(group_id, {}).get(channel_key, {}).get('enabled', False):
                    continue

                # Check if we have programmes for this group
                if group_id not in group_tv_guides:
                    programmes = []
                    for day_delta in range(0, 4):
                        programmes.extend(grab_programmes(group_id, day_delta))
                    group_tv_guides[group_id] = programmes

                # Get the correct xmltv id
                if lang:
                    xmltv_id = channel_infos['available_languages'][lang].get('xmltv_id')
                else:
                    xmltv_id = channel_infos.get('xmltv_id')
                if xmltv_id:
                    xmltv_ids_to_keep.append(xmltv_id)

        # Send all programmes of enabled channels
        for group_id, programmes in group_tv_guides.items():
            for p in programmes:
                if p.get('channel') not in xmltv_ids_to_keep:
                    continue
                if not p.get('stop'):
                    continue
                epg = dict(
                    start=p.get('start'),
                    stop=p.get('stop'),
                    title=p.get('title'),
                    description=p.get('desc'),
                    subtitle=p.get('sub-title'),
                    episode=p.get('episode'),
                    genre=p.get('category'),
                    image=p.get('icon'),
                    # credits=p.get('credits'), TODO: fix this in programme_post_treatment_iptvmanager
                )
                if p['channel'] not in epg_channels:
                    epg_channels[p['channel']] = []
                epg_channels[p['channel']].append(epg)
        return dict(version=1, epg=epg_channels)


# Functions called by IPTV Manager

@Script.register
def channels(plugin, port):
    """ Generate channel data for the Kodi PVR integration.

    Args:
        plugin (codequick.script.Script)
        port (str): Socket port to use
    """
    plugin.log('IPTV Manager is grabbing channels data')
    IPTVManager(int(port)).send_channels()


@Script.register
def epg(plugin, port):
    """ Generate EPG data for the Kodi PVR integration.

    Args:
        plugin (codequick.script.Script)
        port (str): Socket port to use
    """
    plugin.log('IPTV Manager is grabbing EPG data')
    IPTVManager(int(port)).send_epg()
