import asyncio
import subprocess
import json
import urllib.request
import websockets

async def run():
    chrome_proc = subprocess.Popen([
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "--headless=new",
        "--remote-debugging-port=9224",
        "--disable-application-cache",
        "--disable-cache",
        "--user-data-dir=C:\\temp\\chrome_test_fresh5",
        "http://127.0.0.1:8000/"   # Load directly
    ])
    try:
        await asyncio.sleep(5)  # Wait longer for page to load
        with urllib.request.urlopen("http://127.0.0.1:9224/json") as r:
            targets = json.loads(r.read().decode())
        print("Targets:", [t.get("title","") for t in targets])
        # Find the MediCodeAI target
        target = next((t for t in targets if "MediCode" in t.get("title","") or "8000" in t.get("url","")), targets[0])
        ws_url = target["webSocketDebuggerUrl"]
        print("Connected to:", target["title"])

        async with websockets.connect(ws_url) as ws:
            msg_id = 1

            async def send_cmd(method, params=None):
                nonlocal msg_id
                cmd = {"id": msg_id, "method": method, "params": params or {}}
                msg_id += 1
                await ws.send(json.dumps(cmd))
                while True:
                    raw = await ws.recv()
                    res = json.loads(raw)
                    if res.get("id") == cmd["id"]:
                        return res

            await send_cmd("Runtime.enable")

            # Check escapeHtml defined
            r = await send_cmd("Runtime.evaluate", {
                "expression": "JSON.stringify({escapeHtmlDefined: typeof escapeHtml === 'function', handleFileSelectedDefined: typeof handleFileSelected === 'function'})",
                "returnByValue": True
            })
            val = r.get("result", {}).get("result", {})
            print("Function check:", val.get("value") or val)

            # Switch to new-claim tab
            r2 = await send_cmd("Runtime.evaluate", {
                "expression": """
                (() => {
                    const nav = document.querySelector('[data-tab="new-claim"]');
                    if (nav) nav.click();
                    return JSON.stringify({
                        navClicked: !!nav,
                        dropzoneExists: !!document.getElementById('dropzone'),
                        fileInputExists: !!document.getElementById('file-input'),
                    });
                })()
                """,
                "returnByValue": True
            })
            val2 = r2.get("result", {}).get("result", {})
            print("New claim tab:", val2.get("value") or val2)

            # Test handleFileSelected
            r3 = await send_cmd("Runtime.evaluate", {
                "expression": """
                (() => {
                    try {
                        const file = new File(["PATIENT ID: PAT-TEST-001\\nDiagnosis: Acute Fever"], "test_report.txt", {type: "text/plain"});
                        handleFileSelected(file);
                        const dz = document.getElementById('dropzone');
                        const btn = document.getElementById('btn-analyze');
                        return JSON.stringify({
                            success: true,
                            fileSelected: !!window._selectedFile,
                            fileName: window._selectedFile ? window._selectedFile.name : null,
                            btnDisabled: btn ? btn.disabled : null,
                            btnText: btn ? btn.textContent.trim() : null,
                            dropzoneHasFileBox: !!(dz && dz.innerHTML.includes('file-selected-box'))
                        });
                    } catch(e) {
                        return JSON.stringify({error: e.toString()});
                    }
                })()
                """,
                "returnByValue": True
            })
            val3 = r3.get("result", {}).get("result", {})
            print("handleFileSelected test:", val3.get("value") or val3)

            await asyncio.sleep(0.5)

            # Test dropzone click after file selected
            r4 = await send_cmd("Runtime.evaluate", {
                "expression": """
                (() => {
                    const dz = document.getElementById('dropzone');
                    const fi = document.getElementById('file-input');
                    if (!fi) return JSON.stringify({error: 'file-input not found'});
                    let inputClicked = false;
                    const orig = fi.click.bind(fi);
                    fi.click = function() { inputClicked = true; };
                    if (dz) dz.click();
                    fi.click = orig;
                    return JSON.stringify({
                        fileInputExistsAfterFileSelect: !!fi,
                        fileInputClickedWhenDropzoneClicked: inputClicked
                    });
                })()
                """,
                "returnByValue": True
            })
            val4 = r4.get("result", {}).get("result", {})
            print("Dropzone click after file selected:", val4.get("value") or val4)

    finally:
        chrome_proc.terminate()
        print("Done.")

asyncio.run(run())
