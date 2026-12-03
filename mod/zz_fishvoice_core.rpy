# DokiDub v0: Fish Audio voice for Doki Doki Literature Club (Ren'Py 6.99.12.4).
# Written without access to the engine, so expect to send back fishvoice_log.txt if something breaks.
# Voices are set in game/zz_fishvoice_config.json: "voices" maps a lowercase character name to a Fish voice ID.

init -2 python:
    import os, json, hashlib, threading, time, re, struct
    from array import array
    try:
        basestring
    except NameError:
        basestring = str
    try:
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError
    except ImportError:
        from urllib2 import Request, urlopen, HTTPError

    FV_LOG = os.path.join(renpy.config.gamedir, "fishvoice_log.txt")

    def fv_level(msg):
        m = msg.lower()
        if "error" in m or "failed" in m or "http" in m or "not loaded" in m:
            return "ERROR"
        if "volume" in m or "cancelled" in m:
            return "WARN"
        if "playing" in m or "fetch ok" in m or "loaded" in m:
            return "OK"
        return "INFO"

    def fv_log(msg):
        try:
            f = open(FV_LOG, "a")
            f.write("%s [%s] %s\n" % (time.strftime("%H:%M:%S"), fv_level(msg), msg))
            f.close()
        except Exception:
            pass

    def fv_bytes(s):
        if isinstance(s, bytes):
            return s
        return s.encode("utf-8")

    # Built-in default voices. Any voice in zz_fishvoice_config.json overrides these,
    # and an empty string in the config keeps the built-in one.
    FV_DEFAULT_VOICES = {
        "yuri": "b52365ac932744fc96296fd5832b502a",
        "natsuki": "4bf602c120db40799d63252f015edd65",
        "sayori": "ee58c915e8c34f0da1f801b33bcad66e",
        "monika": "8ef23519b6314cf984fe494ba6bb182d",
    }
    FV_DEFAULT_VOLUME = {"yuri": 1.10, "natsuki": 2.00, "sayori": 1.30, "monika": 0.70}
    FV_CFG = {"cache_dir": "", "api_key": "", "voices": dict(FV_DEFAULT_VOICES), "model": "s2.1-pro-free",
               "muted": False, "master": 1.0, "sanitize": True, "pronounce": {}}
    # Default emotion per character. "!" and "?" in a line override it.
    FV_DEFAULT_EMOTION = {"yuri": "shy", "natsuki": "angry", "sayori": "happy", "monika": "confident"}
    FV_VOLUME = {}
    FV_CFG_PATH = os.path.join(renpy.config.gamedir, "zz_fishvoice_config.json")
    FV_LIVE_MTIME = [0]
    try:
        f = open(FV_CFG_PATH)
        user_cfg = json.load(f)
        f.close()
        for k, v in user_cfg.get("voices", {}).items():
            FV_CFG["voices"][k.lower()] = v or ""
        for k, v in user_cfg.get("emotions", {}).items():
            if v:
                FV_DEFAULT_EMOTION[k.lower()] = v
        for k, v in user_cfg.get("volumes", {}).items():
            try:
                FV_VOLUME[k.lower()] = float(v)
            except (TypeError, ValueError):
                pass
        for k in ("cache_dir", "api_key", "model"):
            if user_cfg.get(k):
                FV_CFG[k] = user_cfg[k]
        FV_CFG["muted"] = bool(user_cfg.get("muted", False))
        try:
            FV_CFG["master"] = float(user_cfg.get("master", 1.0))
        except (TypeError, ValueError):
            pass
        FV_CFG["sanitize"] = bool(user_cfg.get("sanitize", True))
        pron = user_cfg.get("pronounce") or {}
        FV_CFG["pronounce"] = dict((k, v) for k, v in pron.items() if v)
    except Exception as e:
        fv_log("config not loaded: %r" % (e,))
    if not FV_CFG.get("cache_dir"):
        FV_CFG["cache_dir"] = os.path.normpath(os.path.join(renpy.config.gamedir, "..", "fish_voice_cache"))


    FV_STATE = {"gen": 0, "status": "", "ready": None, "playing": False}
    FV_PREFETCH = []
    FV_PREFETCH_LOCK = threading.Lock()

    def fv_clean(text):
        text = re.sub(r"\{[^}]*\}", "", text)
        text = re.sub(r"\[[^\]]*\]", "", text)
        text = text.replace("~", "")
        if FV_CFG.get("sanitize", True):
            # "S-S-Sayori" becomes "S... S... Sayori" so Fish doesn't read the hyphens
            text = re.sub(r"\b([A-Za-z])-(?=\1)", r"\1... ", text)
        return text.strip()

    def fv_pronounce(text):
        # Pronunciation table from the launcher. Only the text sent to Fish changes.
        for word, sound in FV_CFG.get("pronounce", {}).items():
            text = re.sub(r"\b%s\b" % re.escape(word), sound, text)
        return text

    def fv_speakable(what):
        return fv_pronounce(fv_clean(what))

    FV_INTERP = re.compile(r"\[([A-Za-z_][A-Za-z0-9_]*)\]")

    def fv_interpolate(text):
        # Ren'Py fills [name] at display time, so the raw text still has the brackets.
        # Look each one up in the store (e.g. [y_name] -> Yuri, [player] -> the player's name).
        def sub(m):
            try:
                val = getattr(renpy.store, m.group(1))
            except Exception:
                return ""
            if isinstance(val, (basestring, int, float)):
                return "%s" % (val,)
            return ""
        return FV_INTERP.sub(sub, text)

    def fv_has_words(text):
        return re.search(r"\w", text, re.U) is not None

    def fv_emotion(name, text):
        return FV_DEFAULT_EMOTION.get(name, "")

    def fv_cache_path(voice, model, text):
        key = hashlib.sha1(fv_bytes("%s|%s|%s" % (voice, model, text))).hexdigest()
        return os.path.join(FV_CFG["cache_dir"], key + "_v2.wav")

    def fv_winhttp_post(host, path, headers, body, is_cancelled):
        # Ren'Py 6.99's Python 2 has no HTTPS, so use Windows' own WinHTTP through ctypes.
        import ctypes
        from ctypes import wintypes
        w = ctypes.windll.winhttp
        k = ctypes.windll.kernel32
        H = ctypes.c_void_p
        DW = wintypes.DWORD
        PDW = ctypes.POINTER(DW)
        w.WinHttpOpen.restype = H
        w.WinHttpOpen.argtypes = [ctypes.c_wchar_p, DW, ctypes.c_wchar_p, ctypes.c_wchar_p, DW]
        w.WinHttpSetOption.argtypes = [H, DW, ctypes.c_void_p, DW]
        w.WinHttpConnect.restype = H
        w.WinHttpConnect.argtypes = [H, ctypes.c_wchar_p, wintypes.WORD, DW]
        w.WinHttpOpenRequest.restype = H
        w.WinHttpOpenRequest.argtypes = [H, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p, DW]
        w.WinHttpSendRequest.argtypes = [H, ctypes.c_wchar_p, DW, ctypes.c_void_p, DW, DW, ctypes.c_void_p]
        w.WinHttpReceiveResponse.argtypes = [H, ctypes.c_void_p]
        w.WinHttpQueryHeaders.argtypes = [H, DW, ctypes.c_wchar_p, ctypes.c_void_p, PDW, PDW]
        w.WinHttpReadData.argtypes = [H, ctypes.c_void_p, DW, PDW]
        w.WinHttpCloseHandle.argtypes = [H]
        session = w.WinHttpOpen(u"DokiDub/0.1", 0, None, None, 0)
        if not session:
            raise RuntimeError("WinHttpOpen failed: %d" % k.GetLastError())
        try:
            tls = wintypes.DWORD(0x0A80)  # TLS 1.0, 1.1, 1.2
            w.WinHttpSetOption(session, 84, ctypes.byref(tls), 4)
            conn = w.WinHttpConnect(session, host, 443, 0)
            if not conn:
                raise RuntimeError("WinHttpConnect failed: %d" % k.GetLastError())
            try:
                req = w.WinHttpOpenRequest(conn, u"POST", path, None, None, None, 0x00800000)
                if not req:
                    raise RuntimeError("WinHttpOpenRequest failed: %d" % k.GetLastError())
                try:
                    hdr = u"".join(u"%s: %s\r\n" % (a, b) for a, b in headers)
                    buf = ctypes.create_string_buffer(body, len(body))
                    ok = w.WinHttpSendRequest(req, hdr, len(hdr), buf, len(body), len(body), None)
                    if not ok:
                        raise RuntimeError("send failed: %d" % k.GetLastError())
                    if not w.WinHttpReceiveResponse(req, None):
                        raise RuntimeError("receive failed: %d" % k.GetLastError())
                    code = wintypes.DWORD(0)
                    size = wintypes.DWORD(4)
                    w.WinHttpQueryHeaders(req, 0x20000013, None, ctypes.byref(code), ctypes.byref(size), None)
                    out = []
                    while True:
                        if is_cancelled():
                            return None, b""
                        chunk = ctypes.create_string_buffer(8192)
                        got = wintypes.DWORD(0)
                        if not w.WinHttpReadData(req, chunk, 8192, ctypes.byref(got)):
                            raise RuntimeError("read failed: %d" % k.GetLastError())
                        if got.value == 0:
                            break
                        out.append(chunk.raw[:got.value])
                    return code.value, b"".join(out)
                finally:
                    w.WinHttpCloseHandle(req)
            finally:
                w.WinHttpCloseHandle(conn)
        finally:
            w.WinHttpCloseHandle(session)

    def fv_fix_wav(data):
        # Streamed WAVs often have a wrong data size, which makes Windows play its error sound.
        # Rewrite the RIFF and data sizes so they match the real file, and report what was wrong.
        if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            return data, "not a RIFF/WAVE file (first bytes %r)" % (data[:12],)
        pos = 12
        seen = []
        while pos + 8 <= len(data):
            cid = data[pos:pos + 4]
            size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
            seen.append("%s=%d" % (cid, size))
            if cid == b"data":
                real = len(data) - (pos + 8)
                fixed = data[:pos + 4] + struct.pack("<I", real) + data[pos + 8:]
                fixed = fixed[:4] + struct.pack("<I", len(fixed) - 8) + fixed[8:]
                note = " ".join(seen) + (" (data size was wrong, fixed to %d)" % real if size != real else " (sizes ok)")
                return fixed, note
            pos += 8 + size + (size & 1)
        return data, " ".join(seen) + " (no data chunk)"

    def fv_apply_volume(dest, gain):
        try:
            return fv_scale_clip(dest, gain)
        except Exception as e:
            fv_log("  volume failed, playing original: %r" % (e,))
            return dest

    def fv_scale_clip(dest, gain):
        # Make a louder or quieter copy of a clip (16-bit WAV only). Returns the file to play.
        if abs(gain - 1.0) < 0.01:
            return dest
        out = dest[:-4] + "_x%d.wav" % int(round(gain * 100))
        if os.path.isfile(out):
            return out
        f = open(dest, "rb")
        data = f.read()
        f.close()
        if data[:4] != b"RIFF":
            return dest
        pos, bits = 12, None
        while pos + 8 <= len(data):
            cid = data[pos:pos + 4]
            size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
            if cid == b"fmt ":
                bits = struct.unpack("<H", data[pos + 22:pos + 24])[0]
            if cid == b"data":
                if bits != 16:
                    return dest
                body = data[pos + 8:pos + 8 + (len(data) - pos - 8) // 2 * 2]
                samples = array(str("h"))
                if hasattr(samples, "frombytes"):
                    samples.frombytes(body)
                else:
                    samples.fromstring(body)
                for i in range(len(samples)):
                    v = int(samples[i] * gain)
                    samples[i] = 32767 if v > 32767 else (-32768 if v < -32768 else v)
                if hasattr(samples, "tobytes"):
                    scaled = samples.tobytes()
                else:
                    scaled = samples.tostring()
                new = data[:pos + 8] + scaled + data[pos + 8 + len(body):]
                tmp = out + ".part"
                f = open(tmp, "wb")
                f.write(new)
                f.close()
                os.rename(tmp, out)
                return out
            pos += 8 + size + (size & 1)
        return dest

    def fv_fetch(voice, model, text, dest, is_cancelled):
        if not os.path.isdir(FV_CFG["cache_dir"]):
            os.makedirs(FV_CFG["cache_dir"])
        body = fv_bytes(json.dumps({"text": text, "reference_id": voice, "format": "wav"}))
        headers = [
            (u"Authorization", u"Bearer " + FV_CFG["api_key"]),
            (u"Content-Type", u"application/json"),
            (u"model", model),
        ]
        fv_log("  fetch start: voice=%s model=%s" % (voice, model))
        t0 = time.time()
        code, data = fv_winhttp_post(u"api.fish.audio", u"/v1/tts", headers, body, is_cancelled)
        ms = int((time.time() - t0) * 1000)
        if code is None:
            fv_log("  fetch cancelled after %d ms (skipped past this line)" % (ms,))
            return False
        if code != 200:
            fv_log("  fetch HTTP %s after %d ms: %r" % (code, ms, data[:300]))
            return False
        fv_log("  fetch ok: %d bytes in %d ms" % (len(data), ms))
        data, wav_note = fv_fix_wav(data)
        fv_log("  wav check: %s" % (wav_note,))
        tmp = dest + ".part"
        out = open(tmp, "wb")
        out.write(data)
        out.close()
        if os.path.isfile(dest):
            os.remove(dest)
        os.rename(tmp, dest)
        return True

    def fv_request(gen, voice, model, text, dest, gain):
        def is_cancelled():
            return FV_STATE["gen"] != gen
        try:
            if os.path.isfile(dest):
                ok = True
            else:
                ok = fv_fetch(voice, model, text, dest, is_cancelled)
        except HTTPError as e:
            try:
                body = e.read()[:300]
            except Exception:
                body = ""
            fv_log("request HTTP error %s: %r" % (e.code, body))
            return
        except Exception as e:
            fv_log("request failed: %r" % (e,))
            return
        if ok and not is_cancelled():
            FV_STATE["ready"] = (gen, fv_apply_volume(dest, gain))

    def fv_prefetch_worker():
        while True:
            time.sleep(0.2)
            job = None
            with FV_PREFETCH_LOCK:
                if FV_PREFETCH:
                    job = FV_PREFETCH.pop(0)
            if job is None:
                continue
            voice, model, text, dest = job
            try:
                if not os.path.isfile(dest):
                    fv_fetch(voice, model, text, dest, lambda: False)
            except Exception as e:
                fv_log("prefetch failed: %r" % (e,))

    def fv_queue_prefetch(voice, model, text, dest):
        with FV_PREFETCH_LOCK:
            FV_PREFETCH.append((voice, model, text, dest))

    def fv_voice_for(name):
        return FV_CFG.get("voices", {}).get(name, "")

    def fv_prefetch_from(node, count):
        if FV_CFG.get("muted"):
            return
        found = 0
        n = node
        while n is not None and found < count:
            cls = type(n).__name__
            if cls == "Menu":
                break
            if cls == "Say" and n.who:
                name = fv_speaker_key(n.who)
                voice = fv_voice_for(name)
                what = n.what if isinstance(n.what, basestring) else ""
                if voice and what:
                    text = fv_speakable(what)
                    full = "[%s] %s" % (fv_emotion(name, text), text)
                    dest = fv_cache_path(voice, FV_CFG["model"], full)
                    if not os.path.isfile(dest):
                        fv_queue_prefetch(voice, FV_CFG["model"], full, dest)
                found += 1
            n = getattr(n, "next", None)

    def fv_on_say(event, **kwargs):
        # Ren'Py 6.99 calls this as callback(event, **kwargs). Never let an error reach the game.
        try:
            fv_handle_say(event)
        except Exception as e:
            fv_log("say hook error: %r" % (e,))

    # DDLC stores names in variables (e.g. y_name = "Yuri"), so resolve through the store.
    FV_ALIASES = {"y": "yuri", "n": "natsuki", "s": "sayori", "m": "monika"}

    def fv_speaker_key(who):
        char = getattr(renpy.store, who, None)
        raw = getattr(char, "name", None) or who
        if isinstance(raw, basestring) and hasattr(renpy.store, raw):
            raw = getattr(renpy.store, raw)
        name = str(raw).strip().lower()
        if name not in FV_CFG.get("voices", {}) and who in FV_ALIASES:
            name = FV_ALIASES[who]
        return name

    def fv_reload_live():
        # Mute, master volume, text cleanup and pronunciation take effect without a restart.
        try:
            mt = os.path.getmtime(FV_CFG_PATH)
            if mt == FV_LIVE_MTIME[0]:
                return
            FV_LIVE_MTIME[0] = mt
            f = open(FV_CFG_PATH)
            c = json.load(f)
            f.close()
            FV_CFG["muted"] = bool(c.get("muted", False))
            FV_CFG["master"] = float(c.get("master", 1.0))
            FV_CFG["sanitize"] = bool(c.get("sanitize", True))
            pron = c.get("pronounce") or {}
            FV_CFG["pronounce"] = dict((k, v) for k, v in pron.items() if v)
            fv_log("settings reloaded: muted=%s master=%s" % (FV_CFG["muted"], FV_CFG["master"]))
        except Exception as e:
            fv_log("live settings reload failed: %r" % (e,))

    def fv_handle_say(event):
        fv_reload_live()
        if event != "begin":
            return
        node = renpy.game.script.lookup(renpy.game.context().current)
        fv_log("say begin: node=%s who=%r" % (type(node).__name__, getattr(node, "who", None)))
        if type(node).__name__ != "Say":
            return
        # Every new line (narration included) cancels the previous clip and any request in flight.
        FV_STATE["gen"] += 1
        gen = FV_STATE["gen"]
        FV_STATE["ready"] = None
        FV_STATE["t_say"] = time.time()
        fv_stop()
        if FV_CFG.get("muted"):
            FV_STATE["status"] = "Muted"
            return
        if not node.who:
            FV_STATE["status"] = "Waiting for next line"
            return
        key = fv_speaker_key(node.who)
        what = node.what if isinstance(node.what, basestring) else ""
        what = fv_interpolate(what)
        fv_log("  speaker=%r voice=%r text_chars=%d" % (key, fv_voice_for(key), len(what)))
        voice = fv_voice_for(key)
        if not voice or not FV_CFG.get("api_key") or not what:
            fv_log("  skipped: voice=%s api_key=%s text=%s" % (bool(voice), bool(FV_CFG.get("api_key")), bool(what)))
            FV_STATE["status"] = "Waiting for next line"
            return
        text = fv_speakable(what)
        if not fv_has_words(text):
            fv_log("  skipped: nothing to say after cleanup (%r)" % (what[:40],))
            FV_STATE["status"] = "Waiting for next line"
            return
        full = "[%s] %s" % (fv_emotion(key, text), text)
        dest = fv_cache_path(voice, FV_CFG["model"], full)
        gain = FV_VOLUME.get(key, FV_DEFAULT_VOLUME.get(key, 1.0)) * FV_CFG.get("master", 1.0)
        if os.path.isfile(dest):
            fv_log("  cached clip: %s (volume %d%%)" % (os.path.basename(dest), round(gain * 100)))
            FV_STATE["ready"] = (gen, fv_apply_volume(dest, gain))
            FV_STATE["status"] = "Talking"
        else:
            fv_log("  requesting clip: %s (volume %d%%)" % (os.path.basename(dest), round(gain * 100)))
            FV_STATE["status"] = "Generating Line"
            t = threading.Thread(target=fv_request, args=(gen, voice, FV_CFG["model"], full, dest, gain))
            t.daemon = True
            t.start()
        fv_prefetch_from(getattr(node, "next", None), 5)

    FV_TICK_LOGGED = [False]
    def fv_tick():
        if not FV_TICK_LOGGED[0]:
            FV_TICK_LOGGED[0] = True
            fv_log("overlay tick is running")
        r = FV_STATE.get("ready")
        if r and r[0] == FV_STATE["gen"]:
            FV_STATE["ready"] = None
            try:
                fv_play(r[1])
                waited = int((time.time() - FV_STATE.get("t_say", time.time())) * 1000)
                fv_log("  playing: %s (%d ms after line start)" % (os.path.basename(r[1]), waited))
                FV_STATE["playing"] = True
                FV_STATE["status"] = "Talking"
            except Exception as e:
                fv_log("play failed: %r" % (e,))
        return None

    def fv_stop():
        # Windows PlaySound with no file stops whatever is playing.
        try:
            import ctypes
            ctypes.windll.winmm.PlaySoundW(None, None, 0)
        except Exception as e:
            fv_log("stop error: %r" % (e,))

    def fv_play(path):
        # Plays through Windows (winmm), so the clip can live anywhere on disk.
        import ctypes
        fv_stop()
        SND_FILENAME = 0x00020000
        SND_ASYNC = 0x0001
        ok = ctypes.windll.winmm.PlaySoundW(u"%s" % (path,), None, SND_FILENAME | SND_ASYNC)
        if not ok:
            raise RuntimeError("PlaySoundW returned 0 for %r" % (path,))

    def fv_overlay():
        # Invisible per-frame hook: it drives clip playback and draws nothing on screen.
        return None

    fv_started = False
    def fv_start_worker():
        global fv_started
        if not fv_started:
            fv_started = True
            t = threading.Thread(target=fv_prefetch_worker)
            t.daemon = True
            t.start()

init -2 python:
    fv_start_worker()
    config.all_character_callbacks.append(fv_on_say)
    config.overlay_functions.append(fv_overlay)
    config.overlay_functions.append(lambda: fv_tick())
    fv_log("DokiDub v0 loaded. Voices configured: %r" % (sorted(FV_CFG.get("voices", {}).keys()),))
    fv_log("  api key set: %s | model: %s | cache dir: %s" % (bool(FV_CFG.get("api_key")), FV_CFG.get("model"), FV_CFG.get("cache_dir")))
    fv_log("  config.all_character_callbacks: %s | config.overlay_functions: %s | renpy.music.register_channel: %s" % (
        hasattr(config, "all_character_callbacks"), hasattr(config, "overlay_functions"), True))
