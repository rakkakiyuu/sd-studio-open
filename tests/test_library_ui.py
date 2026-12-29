"""Run with Python and Chrome. Use a disposable directory, never a live profile."""
import argparse
import json
from pathlib import Path
import re
import os
import subprocess
import tempfile

WEB = Path(__file__).resolve().parents[1] / "client/web"
CASES = [(320, "en"), (360, "ja"), (390, "zh"), (600, "en"), (900, "zh"), (1366, "en")]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--chrome", default=os.environ.get("CHROME_PATH", r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    args = parser.parse_args()
    work = Path(tempfile.mkdtemp(dir=args.work)).resolve()
    index = (WEB / "index.html").read_text("utf-8")
    modal = index[index.index('<div class="modal" id="libModal"'):].split("<!--")[0]
    modal = modal.replace('id="libModal" hidden', 'id="libModal"')
    files = re.findall('src="/static/([^"]+.js)"', index)
    scripts = []
    for name in files[files.index("library_labels.js"):files.index("app.js")+1] + ["gallery_strip.js"]:
        content = (WEB / name).read_text("utf-8")
        if name == "app.js":
            content = content.rstrip().removesuffix("init();")
        (work / name).write_text(content, "utf-8")
        scripts.append(f'<script src="{name}"></script>')
    data = {name: json.loads((WEB / name).read_text("utf-8")) for name in
            ["prompt_library.json", "prompt_library_extra.json", "prompt_modifiers.json",
             "library_community_labels.json"]}
    (work / "fixtures.js").write_text("const fixtures=" + json.dumps(data) +
        ";\nwindow.fetch=async url=>({ok:true,json:()=>fixtures[url.split('/').pop()]});", "utf-8")
    css = "\n".join((WEB / name).read_text("utf-8") for name in ("style.css", "studio.css"))
    child = ('<!DOCTYPE html><meta charset="utf-8"><style>' + css +
             '*{animation:none!important;transition:none!important}</style><div id="toasts"></div><textarea id="prompt"></textarea>' +
             modal + '<script src="fixtures.js"></script>' + ''.join(scripts) +
             '<script src="checks.js"></script>')
    (work / "child.html").write_text(child, "utf-8")
    (work / "checks.js").write_text(CHECKS, "utf-8")
    page = """<!DOCTYPE html><pre id="results"></pre><script>
    addEventListener('message',e=>document.querySelector('pre').textContent+=JSON.stringify(e.data)+'\\n');
    </script>""" + "".join(f'<iframe width="{w}" height="800" src="child.html?{lang}"></iframe>'
                           for w, lang in CASES)
    (work / "test.html").write_text(page, "utf-8")
    result = subprocess.run([args.chrome, "--headless", "--disable-gpu", "--no-first-run",
        "--disable-background-networking", "--disable-extensions", "--no-default-browser-check",
        f"--user-data-dir={work / 'profile'}", "--virtual-time-budget=6000", "--dump-dom",
        (work / "test.html").as_uri()], capture_output=True, timeout=60, check=True)
    text = result.stdout.decode("utf-8")
    lines = text.split('<pre id="results">')[1].split('</pre>')[0].splitlines()
    for line in lines:
        print(line)
    values = [json.loads(line) for line in lines]
    if sorted((v.get("width", 0), v.get("lang", "")) for v in values) != sorted(CASES) or not all(v.get("ok") for v in values):
        raise SystemExit(1)


CHECKS = r"""
(async () => {
  const lang = location.search.slice(1);
  const errors = [];
  const check = (ok, msg) => { if (!ok) errors.push(msg); };
  const mobile = innerWidth < 768;
  document.documentElement.className = mobile ? 'mobile local-shell theme-light' : '';
  const labels = {
    en: ['Compound tag','Insert combination','Cancel combination','Collapse'],
    ja: ['複合タグ','組み合わせを追加','組み合わせを解除','折りたたむ']
  }[lang];
  await loadLibraryData();
  S.libraryTarget = 'prompt';
  // Exercise the real prompt sorter with the entire catalog in reverse.
  const terms = S.library.categories.flatMap(c => c.items.map(item => item.en));
  const sample = {value: ['(handwritten:1.2)', ...terms.reverse()].join(', ')};
  sortPromptTerms(sample);
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(sample.value));
  const hex = Array.from(new Uint8Array(digest), n=>n.toString(16).padStart(2,'0')).join('');
  check(hex === '9a92a0aabe047588daead42b9056dd736824c561891fa1a4f11010ac92c25a15', 'prompt ordering or tags changed');
  LIB_PAGES.forEach((page, i) => {
    S.libPage = i;
    renderLibraryNavigation(S.library.categories, '__page');
    const ids = Array.from($('libCats').querySelectorAll('[data-cat]'), el => el.dataset.cat);
    check(JSON.stringify(ids) === JSON.stringify(page.categories), 'category keys or order');
    check(!$('libCats').querySelector('.lib-section'), 'unexpected grouping');
  });
  check($('libJpHint') && S.libDuplicateStats, 'community label summary');
  S.libPage = 1;
  S.libSel[1] = '';
  S.libQuery = 'hoodie';
  bindLibraryNavigation();
  renderLibrary();
  const row = Array.from(document.querySelectorAll('.lib-row')).find(r=>r.dataset.en==='hoodie');
  row.querySelector('[data-combine]').click();
  const box = $('libModsBody');
  const chip = en => box.querySelector('[data-mod="'+en+'"]');
  const head = document.querySelector('.lib-mods-head');
  const buttons = [...head.querySelectorAll('button')];
  function translate() {
    if (labels) [head.querySelector('b'), ...buttons].forEach((el,i)=>el.textContent=labels[i]);
  }
  function geometry() {
    const rect = head.getBoundingClientRect();
    return buttons.map(b=>{
      const r=b.getBoundingClientRect();
      check(r.left >= rect.left-1 && r.right <= rect.right+1 && b.scrollWidth<=b.clientWidth+1,'clipped');
      return [r.x, r.y-rect.y, r.width, r.height].map(Math.round);
    });
  }
  translate();
  const before=JSON.stringify(geometry());
  const initial = [...box.querySelectorAll('[data-mod]')];
  const layout = () => [...box.querySelectorAll('[data-mod]')].map(b=>[b.offsetLeft,b.offsetTop,b.offsetWidth]);
  const grid = JSON.stringify(layout());
  const picks=['white','floral print','silk','pleated','lace-trimmed'];
  for (const en of picks) {
    chip(en).click();
    translate();
    check(before===JSON.stringify(geometry()),'actions moved');
    check(grid===JSON.stringify(layout()),'chips moved');
    check(chip(en).classList.contains('active'),'selection lost');
  }
  check(initial.every(b=>b.isConnected),'rebuilt');
  check(!$('btnComboInsert').disabled && !$('prompt').value,'draft');
  const value=comboText('hoodie');
  check($('libModsNow').textContent.includes(value),'preview');
  check(head.scrollWidth<=head.clientWidth+1,'overflow');
  check(value === 'pleated lace-trimmed white floral print silk hoodie', 'modifier order');
  const expanded = $('libModsNow');
  check(expanded.scrollWidth <= expanded.clientWidth + 1,'preview overflow');
  const active = chip('white');
  active.focus({preventScroll:true});
  active.click();
  check(!active.classList.contains('active') && document.activeElement === active, 'deselect/focus');
  changeTarget();
  function changeTarget() {
    S.libraryTarget = 'rpPrompt';
    insertCombo();
    check(!S.modBase && !$('prompt').value,'wrong target');
    S.libraryTarget = 'prompt';
  }
  resetLibraryDrafts();
  startCombo("hoodie");
  chip("white").click();
  insertCombo();
  check($("prompt").value.trim() === "white hoodie", "combined tag");
  renderPickedTerms();
  $("libPickedList").querySelector("[data-rmterm]").click();
  check(!$("prompt").value.trim(), "remove tag");
  const category = document.querySelector('.lib-cat');
  const searches = ['h','ho','hoo','hood','hoodie','白','lace','missing_xyz',''];
  const counts = [];
  const selections = [];
  const start = performance.now();
  for (const term of searches) {
    S.libQuery = term;
    renderLibrary();
    const found = Array.from(document.querySelectorAll('#libList .lib-row'));
    counts.push(found.length);
    selections.push([$('libCount').textContent, found.map(r=>[r.dataset.en,r.dataset.cat,r.textContent])]);
  }
  const ms = Math.round(performance.now()-start);
  check(category.isConnected,'replaced category buttons');
  for (const [page,def] of LIB_PAGES.entries()) {
    S.libPage = page;
    for (const cat of ['__page', ...def.categories]) {
      S.libSel[page] = cat;
      renderLibrary();
      selections.push([$("libCount").textContent, Array.from(document.querySelectorAll("#libList .lib-row"),
          r=>[r.dataset.en,r.dataset.cat,r.textContent])]);
    }
  }
  S.libPage = 1;
  const signature = JSON.stringify(selections).split('').reduce((acc,c)=>Math.imul(acc^c.charCodeAt(0),16777619),2166136261);
  const signatureCount = selections.length;
  check(signature === -1103247004 && signatureCount === 52, '1.0.3 library results changed');
  check(counts[0] > counts[4] && counts[4] > 0 && counts[7] === 0 && counts.at(-1) === 600,'search results');
  S.custom = [{id:'custom', text:'a'.repeat(180),name:'b'.repeat(170)}];
  S.libSel[1]='__custom';
  renderLibrary();
  $("libList").querySelector("[data-edit]").click();
  check($("customName").value === S.custom[0].name, "edit");
  const custom = document.querySelector('#libList .lib-row');
  check(custom.scrollWidth<=custom.clientWidth+1,'custom overflow');
  const text=custom.querySelector('.lib-jp');
  check(text.getBoundingClientRect().right <= custom.querySelector('.custom-actions').getBoundingClientRect().left+1,'custom overlap');
  const picked = $('libPickedList');
  picked.innerHTML='<div class="lib-picked-row custom-group"><span class="lp-en">tag</span><span class="lp-jp">meaning</span><span class="lp-cat">Custom combination 123456/123456</span><span class="lp-actions"><button>x</button></span></div>';
  check(picked.scrollWidth<=picked.clientWidth+1,'picked overflow');
  check(picked.querySelector('.lp-en').clientWidth>30,'picked text squeezed');
  document.body.insertAdjacentHTML("beforeend", '<div class="settings-list"><a href="#" class="settings-row">Feedback</a></div><div id="strip" class="i2i-strip"></div><button id="more"></button>');
  check(getComputedStyle(document.querySelector("a.settings-row")).textDecorationLine === "none", "feedback underline");
  let stale, pickedId;
  const gallery = SDGalleryStrip.create({stripId:"strip",moreId:"more",pickerTitle:"Choose a reference image",
    onPick:item=>pickedId=item.id, fetchPage:(offset,limit,fav)=>fav
      ? {items:[{id:offset+8}],total:2} : new Promise(resolve=>stale=resolve)});
  const pending = gallery.open();
  const filter = document.querySelector(".reference-favorites");
  filter.click();
  await Promise.resolve();
  const first = $("strip").firstElementChild;
  stale({items:[{id:1}],total:1});
  await pending;
  await gallery.loadMore();
  check(filter.getAttribute("aria-pressed")==="true" && gallery.state.items.map(i=>i.id).join()==="8,9","favorite pages");
  check(first && first === $("strip").firstElementChild, "thumbnail replaced");
  check(filter.parentNode.scrollWidth<=filter.parentNode.clientWidth+1, "picker overflow");
  first.click();
  check(pickedId===8,"pick favorite");
  for (const id of ["model","btnGenerate","seed"]) if (!$(id)) {
    const el=document.createElement("input"); el.id=id; document.body.append(el);
  }
  $("btnGenerate").disabled=false;
  $("prompt").value="hoodie";
  S.status={webui:{api_alive:true}};
  mobileLorasReady=()=>true;
  flushModelGenerationPreset=async()=>{};
  generationSnapshot=()=>({prompt:"hoodie"});
  trackGenerationJob=refreshJobs=toast=()=>{};
  let posts=0;
  api=async()=>({ok:true,job:{id:++posts,title:"test"}});
  await Promise.all([generate(),generate()]);
  await generate();
  check(posts===1,"duplicate generation");
  S.nextGenerationAt=0;
  await generate();
  check(posts===2,"later generation blocked");
  for (const id of ["loraGrid","loraGridCount"]) if (!$(id)) {
    const el=document.createElement("div"); el.id=id; document.body.append(el);
  }
  pollDownloads=()=>{};
  let probes=0;
  api=async path=>{
    check(path.startsWith("/api/online/file-info?") && path.includes("inspect=1"),"unexpected probe");
    probes++;
    return {ok:true,train_target:"unet",header_inspected:true};
  };
  const cards=Array.from({length:10},(_,i)=>({id:i+1,version_id:i+101,type:"LORA",name:"Model "+i}));
  renderOnlineResults(cards,"Model","","civitai.red");
  const firstOnline=$("loraGrid").querySelector(".online-card");
  check(firstOnline && !firstOnline.querySelector(".pick"),"online multi-select checkbox remained");
  firstOnline.click();
  check(!firstOnline.classList.contains("picked"),"online card click should not multi-select");
  const details=$("loraGrid").querySelector("details");
  check(probes===0 && details,"unexpected automatic header download");
  details.open=true;
  details.dispatchEvent(new Event("toggle"));
  await Promise.all([...onlineTargetPending.values()]);
  check(probes===1 && $("loraGrid").querySelector(".oc-target").textContent.includes("UNet"),"on-demand probe");
  details.dispatchEvent(new Event("toggle"));
  check(probes===1,"repeated probe");
  api=async()=>({ok:false,retry_after:68});
  try { await fetchOnlineCatalog({query:"model"}); check(false,"rate limit not reported"); }
  catch(error) { check(error.message.includes("68"),"rate limit wait lost"); }
  // Empty or duplicate page stops automatic consecutive paging and exposes manual load-more.
  S.loraMode=true; S.onlineFilters={query:"demo",type:"LORA",source:"civitai.red"};
  S.onlineSeen=new Set(); S.onlineAutoPaused=false; S.onlineRetry=false;
  renderOnlineResults([{id:1,version_id:101,type:"LORA",name:"Demo 1"}],"demo","c1","civitai.red");
  let pageCalls=0;
  api=async()=>{ pageCalls++; return {ok:true,items:[{id:1,version_id:101,type:"LORA",name:"Demo 1"}],next_cursor:"c2"}; };
  await loadMoreOnline();
  check(pageCalls===1 && S.onlineAutoPaused && $("loraGrid").querySelector("[data-catalog-retry]"),"duplicate page did not pause auto-paging");
  scheduleOnlineAutoFill();
  await new Promise(r=>setTimeout(r,0));
  check(pageCalls===1,"auto-paging kept firing after duplicate page");
  // Cover 429 stops preview fallback and cross-card retries.
  const coverBox=document.createElement("div");
  coverBox.innerHTML=`<div class="c1"><img data-online-cover="/api/online/cover?url=a" data-online-previews='["/api/online/cover?url=a","/api/online/cover?url=b"]' hidden><button class="cover-retry" hidden></button></div>`;
  document.body.append(coverBox);
  const origFetch=window.fetch, origIO=window.IntersectionObserver;
  let coverFetches=0, fetchDone;
  const firstFetch=new Promise(r=>{ fetchDone=r; });
  window.IntersectionObserver=undefined;
  const earlier=document.createElement("div");
  earlier.innerHTML='<img data-online-cover="/api/online/cover?url=failed" hidden><button class="cover-retry" hidden></button>';
  coverBox.append(earlier);
  window.fetch=async(url)=>{ if(String(url).endsWith("failed")) return new Response("{}",{status:500});
    await new Promise(r=>setTimeout(r,50)); coverFetches++; fetchDone(); return new Response("{}",{status:429,headers:{"Retry-After":"30"}}); };
  window.SDOnlineCovers.mount(coverBox);
  await firstFetch;
  await new Promise(r=>setTimeout(r,20));
  const secondCard=document.createElement("div");
  secondCard.innerHTML=`<img data-online-cover="/api/online/cover?url=c" data-online-previews='["/api/online/cover?url=c"]' hidden><button class="cover-retry" hidden></button>`;
  coverBox.append(secondCard);
  window.SDOnlineCovers.mount(coverBox,{append:true,elements:[secondCard]});
  await new Promise(r=>setTimeout(r,20));
  await new Promise(r=>setTimeout(r,1300));
  window.fetch=origFetch; window.IntersectionObserver=origIO;
  check(coverFetches===1 && [...coverBox.querySelectorAll(".cover-retry")].every(b=>!b.hidden),"cover 429 did not stop retries");
  window.SDOnlineCovers.clear(coverBox);
  coverBox.remove();
  parent.postMessage({width:innerWidth,lang,ms,counts,signature,signatureCount,ok:!errors.length,errors:[...new Set(errors)],value},'*');
})().catch(e=>parent.postMessage({error:String(e),trace:e.stack.slice(0,240)},'*'));
"""

if __name__ == "__main__":
    main()
