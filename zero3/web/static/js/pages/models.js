import {sameId, segment} from "../api.js";
import {badge, button, caption, confirmAction, dateText, el, empty, head, icon, modelTitle, panel, row, select, toast} from "../ui.js";
import {importModel} from "../components/import-model.js";
import {deploymentDialog} from "../components/deploy.js";
import {statusName} from "./deployments.js";

export async function library(ctx) {
  const [models, runs] = await Promise.all([ctx.get("/api/models"), ctx.get("/api/deployments")]);
  const runFor = m => runs.find(r => sameId(r.model_id,m.id));
  const upload = button("导入模型", () => importModel(ctx,null,models), "primary","plus");
  const stats = [["models","模型总数",models.length],["start","已部署",runs.length],["check","运行中",runs.filter(r=>r.status==="running").length],["storage","模型文件",models.reduce((n,m)=>n+(m.backends?.length||0),0)]];
  const root = el("div",{class:"content library-view"},head("模型管理","管理模型文件、版本与部署状态"),
    el("div",{class:"summary-grid"},stats.map(([glyph,label,value])=>el("div",{class:"panel summary-card"},icon(glyph,32),el("div",{},caption(label),el("strong",{},String(value)))))));
  const q = el("input",{type:"search",placeholder:"搜索模型名称或版本","aria-label":"搜索模型"});
  const backend = select([["","全部格式"],["cpu","ONNX / CPU"],["npu","RKNN / NPU"]],"","筛选格式");
  const state = select([["","全部状态"],["available","未部署"],["running","运行中"],["stopped","已停止"],["failed","失败"],["unknown","状态未知"],["starting","启动中"],["stopping","停止中"]],"","筛选状态");
  const result = el("section",{class:"panel model-table"});
  const count = caption("");
  function paint(){
    const key=q.value.trim().toLowerCase();
    const filtered=models.filter(m=>(!key || (m.name+" "+m.version).toLowerCase().includes(key)) && (!backend.value || m.backends.includes(backend.value)) && (!state.value || (runFor(m)?.status||"available")===state.value));
    result.replaceChildren();
    if(!filtered.length){
      result.append(empty(models.length?"没有匹配的模型":"仓库尚无模型版本",models.length?"请调整搜索或筛选条件。":"导入 ONNX 或 RKNN，或先转换 PyTorch 权重。",models.length?null:button("打开模型转换",()=>ctx.go("conversion"),"quiet","conversion")));
    } else {
      result.append(el("div",{class:"model-table-head"},["模型名称","版本","格式 / 后端","状态","创建时间","操作"].map(s=>el("span",{},s))));
      for(const m of filtered){
        const run=runFor(m);
        const del=button("删除",()=>confirmAction("删除模型版本","将删除 "+m.name+" "+m.version+" 的模型文件。有部署引用时请先移除实例。","删除版本",async()=>{await ctx.write("/api/models/"+segment(m.id),"DELETE");toast("模型版本已删除");ctx.refresh();}),"danger","trash");
        if(run) {del.disabled=true;del.title="请先在部署运行中移除实例";}
        const primary=run?button(run.status==="running"?"调试":"查看部署",()=>ctx.go(run.status==="running"?"monitor":"deployments",{model:m.id,deployment:run.id}),"outline-green"):button("部署",()=>deploymentDialog(ctx,m),"outline-green","start");
        result.append(el("article",{class:"model-card model-table-row"},
          modelTitle(m,true,m.version),el("span",{},m.version),
          row(...m.backends.map(k=>badge(k==="cpu"?"ONNX · CPU":"RKNN · NPU",k==="cpu"?"format-cpu":"format-npu"))),
          el("div",{},badge(run?statusName(run.status):"可用",run?.status==="running"||!run?"live":run.status==="failed"?"bad":"")),
          el("span",{class:"caption"},dateText(m.created)),
          row(primary,button("管理文件",()=>importModel(ctx,m),"quiet"),del)));
      }
    }
    count.textContent="显示 "+filtered.length+" / "+models.length+" 个模型版本";
  }
  q.oninput=paint;backend.onchange=paint;state.onchange=paint;
  root.append(el("div",{class:"library-toolbar"},q,backend,state,upload),result,count);
  paint();
  if(ctx.params.get("import")==="1") requestAnimationFrame(()=>{if(!ctx.signal.aborted)importModel(ctx,null,models);});
  return root;
}
