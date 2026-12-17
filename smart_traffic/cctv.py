"""CCTV cameras: stream links for common brands, finding cameras on the network (ONVIF),
testing a connection, and saving cameras with the password protected (Windows DPAPI).

Most IP cameras and DVR/NVR recorders share their live video over RTSP:
    rtsp://USER:PASSWORD@IP:554/<brand-specific path>
"""

import base64
import json
import os
import re
import socket
import threading
import time
import uuid
from urllib.parse import quote

from .config import load_json, save_json

# name -> (default port, main-stream path, sub-stream path, default user, note)
# {ch} = channel number (1 for a single camera; DVR/NVR: the camera's channel)
BRANDS = {
    "Hikvision / HiLook / Prama": (554, "/Streaming/Channels/{ch}01", "/Streaming/Channels/{ch}02",
                                   "admin", "Most common in Pakistan. Works for cameras and DVR/NVR."),
    "Dahua / CP Plus / Imou / Amcrest": (554, "/cam/realmonitor?channel={ch}&subtype=0",
                                         "/cam/realmonitor?channel={ch}&subtype=1", "admin",
                                         "Same link for Dahua-made brands and their recorders."),
    "Uniview (UNV)": (554, "/unicast/c{ch}/s0/live", "/unicast/c{ch}/s1/live", "admin", ""),
    "TP-Link Tapo / VIGI": (554, "/stream1", "/stream2", "",
                            "Tapo: create a 'Camera Account' in the Tapo app (Advanced settings) "
                            "and use that username and password here."),
    "Reolink": (554, "/h264Preview_{ch2}_main", "/h264Preview_{ch2}_sub", "admin",
                "Turn on RTSP in the Reolink app: Settings > Network > Advanced > Port settings."),
    "EZVIZ": (554, "/H.264", "/h264/ch{ch}/sub/av_stream", "admin",
              "The password is the 6-letter verification code on the camera's sticker. "
              "Turn off 'Image encryption' in the EZVIZ app."),
    "Axis": (554, "/axis-media/media.amp", "/axis-media/media.amp?resolution=640x360", "root", ""),
    "Hanwha / Wisenet (Samsung)": (554, "/profile2/media.smp", "/profile3/media.smp", "admin", ""),
    "Phone as camera (IP Webcam app)": (8080, "/video", "/video", "",
                                        "Install 'IP Webcam' on an Android phone, press Start "
                                        "server and use the IP shown on the phone."),
    "Other / I have the full link": (554, "", "", "", "Paste the full rtsp:// or http:// link."),
}
FULL_LINK = "Other / I have the full link"
PHONE = "Phone as camera (IP Webcam app)"


def build_url(brand, ip, port=None, user="", password="", channel=1, stream="Main", full=""):
    """The stream link for a camera. Password and username are URL-encoded safely."""
    if brand == FULL_LINK:
        return full.strip()
    dport, main, sub, _, _ = BRANDS[brand]
    path = (main if stream == "Main" else sub).format(ch=int(channel), ch2=f"{int(channel):02d}")
    port = int(port or dport)
    ip = ip.strip().replace("http://", "").replace("rtsp://", "").strip("/")
    scheme = "http" if brand == PHONE else "rtsp"
    auth = ""
    if user:
        auth = quote(user, safe="") + (":" + quote(password, safe="") if password else "") + "@"
    return f"{scheme}://{auth}{ip}:{port}{path}"


def hide_password(url):
    return re.sub(r"(://[^:/@]+:)[^@]*@", r"\1•••@", url or "")


def test_url(url, timeout=12):
    """Try to read one frame. Returns (frame, None) or (None, error text)."""
    result = {}

    def work():
        import cv2
        from .sources import STREAM_HELP
        try:
            cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
            if not cap.isOpened():
                result["err"] = "The camera did not answer.\n\n" + STREAM_HELP
                return
            for _ in range(30):
                ok, frame = cap.read()
                if ok and frame is not None:
                    result["frame"] = frame
                    break
            cap.release()
            if "frame" not in result:
                result["err"] = "Connected, but no picture came.\n\n" + STREAM_HELP
        except Exception as e:
            result["err"] = f"{e}\n\n{STREAM_HELP}"

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        return None, "No answer after %d seconds.\n\n" % timeout + __import__(
            "smart_traffic.sources", fromlist=["x"]).STREAM_HELP
    return result.get("frame"), result.get("err")


# ------------------------------------------------------ find on network --
_PROBE = """<?xml version="1.0" encoding="UTF-8"?>
<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope"
 xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing"
 xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery"
 xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
<e:Header><w:MessageID>uuid:{id}</w:MessageID>
<w:To e:mustUnderstand="true">urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>
<w:Action e:mustUnderstand="true">http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action>
</e:Header><e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body>
</e:Envelope>"""


def guess_brand(text):
    t = (text or "").lower()
    for key, brand in (("hikvision", "Hikvision / HiLook / Prama"), ("hilook", "Hikvision / HiLook / Prama"),
                       ("dahua", "Dahua / CP Plus / Imou / Amcrest"), ("cpplus", "Dahua / CP Plus / Imou / Amcrest"),
                       ("cp plus", "Dahua / CP Plus / Imou / Amcrest"), ("imou", "Dahua / CP Plus / Imou / Amcrest"),
                       ("amcrest", "Dahua / CP Plus / Imou / Amcrest"), ("uniview", "Uniview (UNV)"),
                       ("unv", "Uniview (UNV)"), ("tp-link", "TP-Link Tapo / VIGI"), ("tapo", "TP-Link Tapo / VIGI"),
                       ("reolink", "Reolink"), ("ezviz", "EZVIZ"), ("axis", "Axis"),
                       ("hanwha", "Hanwha / Wisenet (Samsung)"), ("samsung", "Hanwha / Wisenet (Samsung)")):
        if key in t:
            return brand
    return None


def discover(timeout=3.0):
    """Find ONVIF cameras and recorders on the local network.
    Returns [{"ip", "name", "brand"}] (brand may be None)."""
    found = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.settimeout(0.5)
        msg = _PROBE.format(id=uuid.uuid4()).encode()
        for _ in range(2):
            sock.sendto(msg, ("239.255.255.250", 3702))
        end = time.time() + timeout
        while time.time() < end:
            try:
                data, addr = sock.recvfrom(65535)
            except socket.timeout:
                continue
            text = data.decode("utf-8", "ignore")
            ip = addr[0]
            m = re.search(r"XAddrs>\s*([^<]+)<", text)
            if m:
                hm = re.search(r"https?://([\d.]+)", m.group(1))
                if hm:
                    ip = hm.group(1)
            scopes = " ".join(re.findall(r"onvif://www\.onvif\.org/(?:name|hardware|mfr)/([^\s<]+)",
                                         text))
            from urllib.parse import unquote
            name = unquote(scopes.replace("_", " ")).strip() or "ONVIF camera"
            found[ip] = {"ip": ip, "name": name[:60], "brand": guess_brand(name)}
    finally:
        sock.close()
    return sorted(found.values(), key=lambda d: tuple(int(x) for x in d["ip"].split(".")))


# ------------------------------------------------------- saved cameras --
def _protect(text):
    if not text:
        return ""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            class BLOB(ctypes.Structure):
                _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
            raw = text.encode("utf-8")
            inp = BLOB(len(raw), ctypes.cast(ctypes.create_string_buffer(raw, len(raw)),
                                             ctypes.POINTER(ctypes.c_char)))
            out = BLOB()
            if ctypes.windll.crypt32.CryptProtectData(ctypes.byref(inp), None, None, None, None,
                                                      0, ctypes.byref(out)):
                data = ctypes.string_at(out.pbData, out.cbData)
                ctypes.windll.kernel32.LocalFree(out.pbData)
                return "dpapi:" + base64.b64encode(data).decode()
        except Exception:
            pass
    return "b64:" + base64.b64encode(text.encode()).decode()


def _unprotect(blob):
    if not blob:
        return ""
    kind, _, data = blob.partition(":")
    try:
        raw = base64.b64decode(data)
        if kind == "b64":
            return raw.decode()
        if kind == "dpapi" and os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class BLOB(ctypes.Structure):
                _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
            inp = BLOB(len(raw), ctypes.cast(ctypes.create_string_buffer(raw, len(raw)),
                                             ctypes.POINTER(ctypes.c_char)))
            out = BLOB()
            if ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(inp), None, None, None, None,
                                                        0, ctypes.byref(out)):
                text = ctypes.string_at(out.pbData, out.cbData).decode("utf-8")
                ctypes.windll.kernel32.LocalFree(out.pbData)
                return text
    except Exception:
        pass
    return ""


def saved():
    """List of saved cameras: dicts with name, brand, ip, port, user, channel, stream, full."""
    return [c for c in (load_json("cameras.json", []) or []) if isinstance(c, dict) and c.get("name")]


def save_camera(cam, password):
    cams = [c for c in saved() if c["name"] != cam["name"]]
    cam = dict(cam, password=_protect(password))
    cams.insert(0, cam)
    save_json("cameras.json", cams[:20])


def delete_camera(name):
    save_json("cameras.json", [c for c in saved() if c["name"] != name])


def camera_url(cam):
    return build_url(cam.get("brand", FULL_LINK), cam.get("ip", ""), cam.get("port"),
                     cam.get("user", ""), _unprotect(cam.get("password", "")),
                     cam.get("channel", 1), cam.get("stream", "Main"),
                     _unprotect(cam.get("full", "")) if cam.get("full", "").startswith(("dpapi:", "b64:"))
                     else cam.get("full", ""))


def protect(text):
    return _protect(text)


def export_json(cam):
    return json.dumps({k: v for k, v in cam.items() if k != "password"}, indent=2)
