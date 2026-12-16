"""Optional, local-only live preview and replay. No web server or remote assets."""

import base64
import html
import json
from pathlib import Path

STYLE = """<!doctype html><meta charset="utf-8"><title>Eckermann desktop experiments</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{background:#151919;color:#edece9;font:17px system-ui;margin:1.5% auto;width:92%}
img{display:block;width:100%}main{position:relative;width:min(100%,125vh);margin:auto}
input{width:100%;accent-color:#e4b372;margin-top:1em}
section{display:flex;align-items:center;justify-content:space-between;margin:1em 0;gap:1em;flex-wrap:wrap}
strong{color:#e4b372}code{overflow-wrap:anywhere}
button,select{border:1px solid #53615a;border-radius:6px;padding:.4em .8em;color:inherit;background:#25312e;font:inherit}
button{cursor:pointer}button:disabled{opacity:.5}
#target{position:absolute;width:18px;height:18px;border:3px solid #f26631;border-radius:50%;
transform:translate(-50%,-50%);box-shadow:0 0 0 1px #fff,0 0 5px #111}
</style>"""


def live(folder, frame, caption):
    (folder / "current.tmp").write_bytes(base64.b64decode(frame["image"]))
    (folder / "current.tmp").replace(folder / "current.jpg")
    page = (
        STYLE
        + '<meta http-equiv="refresh" content="1"><section><strong>Live</strong>'
        + html.escape(caption)
        + '</section><main><img alt="Desktop" src="current.jpg"></main>'
    )
    (folder / "live.tmp").write_text(page)
    (folder / "live.tmp").replace(folder / "live.html")


def timeline(folder):
    for line in (folder / "results.jsonl").read_text().splitlines():
        row = json.loads(line)
        if "instruction" not in row:
            continue
        tag = row["case"] + "-" + row["lang"]
        for i, event in enumerate(row["events"]):
            action = event.get("action", {})
            marker = [action["x"] / 10, action["y"] / 10] if "x" in action else None
            if event.get("pointer"):
                steps = event["pointer"][0]["actions"]
                if steps:
                    marker = [steps[0]["x"] / 19.2, steps[0]["y"] / 10.8]
            status = "Stale" if event.get("stale") else "Blocked" if event.get("blocked") else ""
            detail = (
                json.dumps(action, ensure_ascii=False) if action else row.get("error", "No action")
            )
            yield [
                tag,
                f"{i:02}.jpg",
                row["instruction"],
                event["at"],
                status + " " + detail,
                marker,
            ]
        if (folder / tag / "final.jpg").is_file():
            score = {None: "Unscored", True: "Passed", False: "Failed"}[row["success"]]
            yield [
                tag,
                "final.jpg",
                row["instruction"],
                row["ms"],
                f"{score} · {row['outcome']}",
                None,
            ]


def replay(folder):
    frames = list(timeline(folder))
    if not frames:
        return
    data = json.dumps(frames, ensure_ascii=False).replace("<", "\\u003c")
    (folder / "replay.html").write_text(
        STYLE
        + """
<section><strong>Desktop replay</strong><select id="trials" aria-label="Trial"></select>
<span id="task"></span><span id="position"></span></section>
<main><img id="screenImage" alt="Desktop"><span id="target" hidden></span></main>
<input type="range" min="0" value="0" id="step" aria-label="Frame">
<section><div><button id="prev">Previous</button> <button id="next">Next</button></div>
<code id="action"></code></section>
<script>
const records="""
        + data
        + """;
const get=id=>document.getElementById(id);
const slider=get("step"), trials=get("trials");
slider.max=records.length-1;
records.forEach(([tag],i)=>{
 if(!i || records[i-1][0]!==tag) trials.add(new Option(tag,i));
});
function render(i){
 slider.value=i;
 const [tag,file,instruction,ms,description,point]=records[i];
 get("screenImage").src=tag+"/"+file;
 get("task").textContent=instruction;
 get("action").textContent=description;
 get("position").textContent=(i+1)+" / "+records.length+" · "+ms+" ms";
 get("prev").disabled=i===0;
 get("next").disabled=i===records.length-1;
 const marker=get("target");
 marker.hidden=!point;
 if(point){marker.style.left=point[0]+"%"; marker.style.top=point[1]+"%";}
 trials.selectedIndex=Array.from(trials.options).findIndex(opt=>opt.text===tag);
}
trials.onchange=()=>render(Number(trials.value));
slider.oninput=()=>render(Number(slider.value));
get("prev").onclick=()=>render(Number(slider.value)-1);
get("next").onclick=()=>render(Number(slider.value)+1);
slider.focus();
render(0);
</script>"""
    )


if __name__ == "__main__":
    import sys

    for directory in sys.argv[1:]:
        replay(Path(directory))
