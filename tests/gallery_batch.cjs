const fs = require("node:fs");
const assert = require("node:assert/strict");
const src = fs.readFileSync(__dirname + "/../client/web/app.js", "utf8");
const body = src.slice(src.indexOf("function selectMode()"), src.indexOf("window.SDGallerySelect"));
const run = new Function("assert", `
let active = false, galleryBatchBusy = false, galleryDownloadBusy = false, galleryLoading = false;
const document = {body:{classList:{contains:()=>active,toggle:(_,v)=>active=v}},querySelectorAll:()=>[]};
const $ = () => ({hidden:true,setAttribute(){},removeAttribute(){}});
const S = {picked:new Set(),gallery:{items:[],total:25,offset:0}};
const updateBatchBar = () => {}, cardIds = item => [item.id];
async function loadGallery(){
  await Promise.resolve();
  S.gallery.items = Array.from({length:25},(_,id)=>({id}));
  S.gallery.offset = 25;
}
${body}
return (async()=>{
  setSelectMode(true);
  const pending = pickNextGalleryBatch();
  setSelectMode(false);
  setSelectMode(true);
  await pending;
  assert.equal(S.picked.size,0);
  await pickNextGalleryBatch();
  assert.equal(S.picked.size,20);
  await pickNextGalleryBatch();
  assert.equal(S.picked.size,25);
})();
`);
run(assert).catch(error=>{ console.error(error); process.exitCode=1; });

// Dispatch a gesture beginning on an interactive filter chip using the installed listeners.
const studio = fs.readFileSync(__dirname + "/../client/web/studio.js", "utf8");
const listeners = {};
let current = "gallery";
const doc = {addEventListener:(type,fn)=>listeners[type]=fn, body:{classList:{contains:()=>false}},querySelectorAll:()=>[]};
new Function("document","homePages","root","show","isCreateOpen",
  studio.slice(studio.indexOf("let swipeStart;"),studio.indexOf("S.showTab = show;")))(
    doc,["gallery","models"],{dataset:{workspace:"gallery"}},page=>current=page,()=>false);
const target = {closest: selector => selector.includes(".lora-filters") ? {} : null};
const touch = (x,y) => ({clientX:x,clientY:y,identifier:7});
for (const vertical of [true,false]) {
  listeners.touchstart({target,touches:[touch(180,80)]});
  if(vertical) listeners.touchmove({touches:[touch(179,115)]});
  listeners.touchend({changedTouches:[touch(45,85)]});
  assert.equal(current,vertical?"gallery":"models");
}
