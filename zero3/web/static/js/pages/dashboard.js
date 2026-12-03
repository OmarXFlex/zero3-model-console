import {sameId} from "../api.js";
import {badge, button, caption, el, head, icon, panel, row} from "../ui.js";
import {importModel} from "../components/import-model.js";
import {statusName} from "./deployments.js";
import {lastInference, metric} from "../telemetry.js";
export async function dashboard(ctx){
  const [models,runs,d]=await Promise.all([ctx.get("/api/models"),ctx.get("/api/deployments"),ctx.get("/api/device")]);
  const latest=lastInference();
  const device=el("a",{class:"panel home-device",href:"#/settings"},el("span",{class:"device-illustration"},icon("device",46)),
    el("div",{class:"device-copy"},el("h2",{},d.name||"ZERO 3W"),caption((d.target||"未知目标")+" · "+(d.backends||[]).map(k=>k.toUpperCase()).join(" / "))),
    badge(d.online?"在线":"未连接",d.online?"live":"bad"));
  const shortcuts=[["上传模型","ONNX / RKNN","upload",()=>importModel(ctx,null,models)],["模型转换","已有模型可跳过","network",()=>ctx.go("conversion")],["部署运行","选择 CPU / NPU","rocket",()=>ctx.go("deployments")],["推理测试","单样本 / 数据集","target",()=>ctx.go("monitor")]];
  const workflow=el("section",{class:"panel home-workflow","aria-label":"模型部署操作入口"});
  shortcuts.forEach(([label,detail,glyph,action],i)=>{
    if(i)workflow.append(el("span",{class:"flow-arrow"},icon("arrow",28)));
    workflow.append(el("button",{type:"button",class:"flow-step",onclick:action},icon(glyph,42),el("strong",{},label),caption(detail)));
  });
  const list=panel(el("div",{class:"between home-panel-title"},el("h2",{},"模型列表（"+models.length+"）"),button("全部",()=>ctx.go("models"),"quiet")));
  if(!models.length)list.append(caption("尚无模型，点击上传模型开始。"));
  models.slice(0,5).forEach(m=>{
    const run=runs.find(r=>sameId(r.model_id,m.id));
    list.append(el("div",{class:"home-model"},el("span",{class:"light-dot"+(run?.status==="running"?" online":"")}),el("div",{class:"home-model-name"},el("strong",{},m.name),caption(m.version)),row(...m.backends.map(k=>badge(k==="cpu"?"ONNX":"RKNN",k==="cpu"?"format-cpu":"format-npu"))),button("详情",()=>ctx.go("models"),"quiet")));
  });
  const monitoring=panel(el("div",{class:"between home-panel-title"},el("h2",{},"推理监控"),button("查看",()=>ctx.go("monitor"),"quiet")),
    el("div",{class:"home-latency"},caption("最近单样本耗时"),el("strong",{},latest?latest.ms.toFixed(3)+" ms":"—")),
    el("div",{class:"pending-chart"},icon("monitor",36),caption("实时吞吐率曲线待接口接入"),caption(runs.filter(r=>r.status==="running").length+" 个实例运行中")));
  const results=panel(el("div",{class:"between home-panel-title"},el("h2",{},"推理结果"),button("调试",()=>ctx.go("monitor"),"quiet")));
  if(latest){
    results.append(caption(latest.model+" · "+latest.name),el("div",{class:"scroll-table"},el("table",{},el("thead",{},el("tr",{},["输出张量","类型","形状"].map(s=>el("th",{},s)))),el("tbody",{},latest.outputs.map(t=>el("tr",{},el("td",{},t.name),el("td",{},t.dtype),el("td",{},JSON.stringify(t.shape))))))));
  } else results.append(el("div",{class:"pending-chart"},icon("target",38),el("strong",{},"等待推理结果"),caption("启动部署后，运行单样本或批量测试。"),button("开始推理测试",()=>ctx.go("monitor"),"outline-green")));
  return el("div",{class:"content home-view"},head("ZERO 3W 模型部署平台",null,row(button("使用手册",()=>ctx.go("settings"),"quiet"),button("刷新",ctx.refresh,"","refresh"))),
    el("div",{class:"home-metrics"},device,metric("CPU 使用率","—","待接口接入"),metric("NPU 使用率","—","待接口接入"),metric("内存使用率","—","待接口接入")),
    workflow,el("div",{class:"home-bottom"},list,monitoring,results));
}
