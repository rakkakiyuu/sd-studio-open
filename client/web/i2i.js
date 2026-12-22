/* Reference image selection on the generation page; normal generation keeps the same prompt and parameters. */
(function () {
  "use strict";

  const el = id => document.getElementById(id);
  const defaultStrength = 0.45;
  let source = null;
  let picker;
  let revision = 0;
  let uploading = false;

  function renderStrength() {
    el("referenceStrengthValue").value = Number(el("referenceStrength").value).toFixed(2);
  }

  function syncReferenceIndicator() {
    const hasControl = (window.SDControlNet?.current?.()?.length || 0) > 0;
    const active = !!source || hasControl;
    document.querySelector("[data-create-section='reference']")?.classList.toggle("has-reference", active);
    document.querySelector(".studio-settings-tabs [data-group='control']")?.classList.toggle("has-reference", active);
  }

  function render() {
    const image = el("referenceImage");
    if (source) image.src = source.url;
    else image.removeAttribute("src");
    image.hidden = !source;
    el("referenceClear").hidden = !source;
    renderStrength();
    el("referenceUpload").disabled = uploading;
    picker?.setSelected(source?.id ?? null);
    syncReferenceIndicator();
  }

  function setSource(value) {
    ++revision;
    uploading = false;
    source = value ? { ...value } : null;
    if (!source && el("referenceFile")) el("referenceFile").value = "";
    render();
    document.dispatchEvent(new Event("sd-generation-reference-updated"));
  }

  function openPicker() {
    if (!picker) {
      picker = window.SDGalleryStrip.create({
        stripId: "referenceStrip",
        pickerTitle: "选择参考图",
        moreId: "referenceMore",
        statusId: "referenceStripStatus",
        onPick(item) {
          const id = Number(item.id);
          setSource({id, url: "/api/image/" + id});
        },
      });
    }
    picker?.setSelected(source?.id ?? null);
    picker?.open();
  }

  async function upload(file) {
    if (!file) return;
    if (file.size > 12 * 1024 * 1024) return toast("图片太大了（上限 12 MB）", "err");
    const attempt = ++revision;
    uploading = true;
    render();
    try {
      const data = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(new Error("读文件失败"));
        reader.readAsDataURL(file);
      });
      const guessedType = typeof guessImageType === "function" ? guessImageType(file) : (file.type || "image/png");
      const payload = String(data).startsWith("data:image/")
        ? data
        : String(data).replace(/^data:[^,]*,/, `data:${guessedType || "image/png"};base64,`);
      const result = await api("/api/upload", {method: "POST", body: JSON.stringify({data: payload})});
      if (!result.ok || !result.id) throw new Error(result.error || "上传失败");
      if (attempt === revision) setSource({upload: result.id, url: result.url});
    } catch (error) {
      if (attempt === revision) toast(uiText("上传失败：{reason}", {reason: uiError(error)}), "err");
    } finally {
      if (attempt === revision) {
        uploading = false;
        render();
      }
    }
  }

  function bind() {
    el("referencePick").addEventListener("click", openPicker);
    el("referenceUpload").addEventListener("click", () => el("referenceFile").click());
    el("referenceFile").addEventListener("change", event => {
      const file = event.target.files?.[0];
      event.target.value = "";
      upload(file);
    });
    el("referenceClear").addEventListener("click", () => setSource(null));
    el("referenceStrength").addEventListener("input", renderStrength);
    document.addEventListener("sd-create-open", syncReferenceIndicator);
    document.addEventListener("sd-controlnet-updated", syncReferenceIndicator);
    requestAnimationFrame(syncReferenceIndicator);
    render();
  }

  window.SDI2I = {
    snapshot() {
      if (!source) return null;
      return {
        ...(source.id ? {source_id: source.id} : {upload_id: source.upload}),
        strength: Number(el("referenceStrength").value),
      };
    },
    uploading: () => uploading,
    resetForBackend() {
      el("referenceStrength").value = defaultStrength;
      setSource(null);
    },
    draft: () => ({source, strength: Number(el("referenceStrength").value)}),
    restoreDraft(draft, oldDenoise) {
      const strength = draft?.strength ?? (oldDenoise == null ? defaultStrength : 1 - Number(oldDenoise));
      el("referenceStrength").value = Number.isFinite(strength) ? strength : defaultStrength;
      const saved = draft?.source;
      setSource(saved?.id || saved?.upload ? saved : null);
    },
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind);
  else bind();
})();
