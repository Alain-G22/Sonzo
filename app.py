from flask import Flask, request, jsonify
import os, json, urllib.request, urllib.parse, ssl, webbrowser
import requests
import base64
import hashlib
import hmac
import time

app = Flask(__name__)

@app.route('/') 
def index():
    return '''
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Sonzo</title>
    <style>
        body {background:#000;color:#fff;font-family:Arial;text-align:center;padding-top:15%;margin:0}
        h1 {color:#1DB954;font-size:4em}
        p {font-size:1.6em;margin:30px}
        #btn {background:#1DB954;color:white;border:none;padding:45px 120px;font-size:2.7em;border-radius:90px;cursor:pointer}
        #btn:active {background:#e74c3c}
        #status {margin:50px;font-size:2em}
    </style>
</head>
<body>
    <h1>Sonzo</h1>
    <p>Tap the button to identify the song</p>
    <button id="btn">Tap to Identify</button>
    <div id="status">Ready</div>

    <script>
        let recorder = null;
        let chunks = [];
        const btn = document.getElementById("btn");
        const status = document.getElementById("status");

        let isRecording = false;

        // Tap to start/stop recording
        btn.addEventListener("click", toggleRecording);
        btn.addEventListener("touchstart", (e) => {
            e.preventDefault();
            toggleRecording(e);
        });

        async function toggleRecording(e) {
            if (isRecording) {
                // Stop recording
                stopRecording();
            } else {
                // Start recording
                if (recorder) return;

                try {
                    const stream = await navigator.mediaDevices.getUserMedia({audio: true});
                    recorder = new MediaRecorder(stream);
                    chunks = [];
                    recorder.ondataavailable = e => chunks.push(e.data);
                    recorder.start();
                    isRecording = true;
                    status.textContent = "Recording…";
                    btn.style.background = "#e74c3c";
                    btn.textContent = "Tap to Stop";
                } catch (err) {
                    status.textContent = "Microphone access denied";
                }
            }
        }

        function stopRecording() {
            if (!recorder) return;
            recorder.stop();
            isRecording = false;
            status.textContent = "Identifying…";
            btn.textContent = "Tap to Identify";
            recorder.onstop = () => {
                const blob = new Blob(chunks, {type: "audio/wav"});
                const fd = new FormData();
                fd.append("audio", blob, "song.wav");

                fetch("/detect", {method: "POST", body: fd})
                .then(r => {
                    if (!r.ok) {
                        throw new Error(`HTTP ${r.status}: ${r.statusText}`);
                    }
                    return r.json();
                })
                .then(d => {
                    if (d.found) {
                        document.body.innerHTML = `
                            <h1>Sonzo Found It!</h1>
                            ${d.album_art ? '<img src="' + d.album_art + '" width="340" style="border-radius:20px"><br><br>' : ''}
                            <h2>${d.title}</h2>
                            <p style="font-size:1.8em">${d.artist}</p>
                            <a href="${d.spotify_url}" target="_blank">
                                <button style="padding:22px 80px;font-size:2em;background:#1DB954;border:none;color:white;border-radius:50px;cursor:pointer">Play on Spotify</button>
                            </a><br><br>
                            <button onclick="location.reload()" style="padding:18px 50px;font-size:1.7em">Try Another Song</button>
                        `;
                    } else {
                        status.textContent = "Not found – try again";
                        btn.style.background = "#1DB954";
                    }
                })
                .catch(err => {
                    console.error("Fetch error:", err);
                    status.textContent = "Error: " + err.message;
                    btn.style.background = "#1DB954";
                });
                recorder = null;
            };
        }
    </script>
</body>
</html>
    '''

@app.route('/detect', methods=['POST'])
def detect():
    print("Detect route called")
    f = request.files['audio']
    print(f"Received file: {f.filename}")
    f.save('temp.wav')

    def safe_remove(path):
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass

    # ACRCloud credentials 
    access_key = "enter access key"
    access_secret = "enter secret key"
    host = "identify-ap-southeast-1.acrcloud.com"
    if not (access_key and access_secret and host):
        safe_remove('temp.wav')
        return jsonify({"found": False, "error": "ACR credentials not set. Edit the code with your ACRCloud values."})

    try:
        http_method = "POST"
        http_uri = "/v1/identify"
        data_type = "audio"
        signature_version = "1"
        timestamp = str(int(time.time()))

        string_to_sign = "\n".join([http_method, http_uri, access_key, data_type, signature_version, timestamp])
        signature = base64.b64encode(hmac.new(access_secret.encode('utf-8'), string_to_sign.encode('utf-8'), hashlib.sha1).digest()).decode('utf-8')

        files = {
            'sample': open('temp.wav', 'rb')
        }
        data = {
            'access_key': access_key,
            'timestamp': timestamp,
            'signature': signature,
            'data_type': data_type,
            'signature_version': signature_version,
            'sample_bytes': str(os.path.getsize('temp.wav'))
        }

        url = f'https://{host}{http_uri}'
        resp = requests.post(url, files=files, data=data, timeout=30)
        safe_remove('temp.wav')
        result = resp.json()
        print('ACR response:', result)

        status = result.get('status', {})
        if status.get('code') == 0:
            music = result.get('metadata', {}).get('music', [])
            if not music:
                return jsonify({"found": False})
            m = music[0]
            title = m.get('title', '?')
            artists = m.get('artists', [])
            artist = artists[0].get('name') if artists else '?'
            album_art = m.get('album', {}).get('cover', '') or ''
            spotify_url = ''
            ext = m.get('external_metadata', {})
            spotify_meta = ext.get('spotify', {}) if ext else {}
            track = spotify_meta.get('track', {}) if spotify_meta else {}
            spotify_url = track.get('external_urls', {}).get('spotify', '') if track else ''
            if not spotify_url:
                # Fallback to Spotify search
                from urllib.parse import quote
                query = quote(f"{title} {artist}")
                spotify_url = f"https://open.spotify.com/search/{query}"
            print(f"Spotify URL: {spotify_url}")

            return jsonify({
                "found": True,
                "title": title,
                "artist": artist,
                "album_art": album_art,
                "preview_url": "",
                "spotify_url": spotify_url
            })
        else:
            return jsonify({"found": False, "error": status.get('msg', 'not found')})
    except Exception as e:
        print('Recognition error:', e)
        safe_remove('temp.wav')
        return jsonify({"found": False, "error": str(e)})

if __name__ == '__main__':
    print("Sonzo is running — http://127.0.0.1:5000")
    webbrowser.open("http://127.0.0.1:5000")
    app.run(port=5000, debug=False)
