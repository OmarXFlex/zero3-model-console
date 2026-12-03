// Browser-session records from actual single-sample API responses only.
// Hardware counters / continuous throughput are deliberately unavailable until an API exists.
import {caption, el, icon, dateText} from "./ui.js";
const recent = [];
export function recordInference(deployment, model, name, result){
  if(!Number.isFinite(result?.elapsed_ms)) return;
  recent.unshift({deployment:String(deployment),model:model.name,version:model.version,name,time:Date.now(),ms:result.elapsed_ms,outputs:result.outputs||[]});
  if(recent.length>30) recent.length=30;
}
export const inferenceRecords=id=>recent.filter(r=>id==null||String(id)===r.deployment);
export const lastInference=()=>recent[0];
export function metric(label,value,detail,glyph){
  return el("div",{class:"panel metric-card"},el("div",{class:"metric-label"},glyph&&icon(glyph,21),label),el("strong",{},value),caption(detail));
}
export function inferenceSummary(id){
  const rows=id==null?[]:inferenceRecords(id);
  const avg=rows.length?rows.reduce((sum,r)=>sum+r.ms,0)/rows.length:null;
  return el("div",{class:"summary-grid monitor-metrics"},
    metric("推理吞吐率","—","实时 FPS 待接口接入","monitor"),
    metric("平均延迟",avg==null?"—":avg.toFixed(3)+" ms",rows.length?rows.length+" 次本页会话实测":"运行单样本后显示","clock"),
    metric("CPU 使用率","—","待接口接入","device"),
    metric("NPU 使用率","—","待接口接入","network"),
    metric("内存使用率","—","待接口接入","storage"));
}
export function inferenceHistory(id){
  const rows=id==null?[]:inferenceRecords(id);
  if(!rows.length)return caption("暂无此实例的单样本推理记录。");
  return el("div",{class:"scroll-table"},el("table",{},el("thead",{},el("tr",{},["时间","输入样本","耗时（ms）","输出张量"].map(t=>el("th",{},t)))),el("tbody",{},rows.map(r=>el("tr",{},el("td",{},dateText(r.time)),el("td",{},r.name),el("td",{},r.ms.toFixed(3)),el("td",{},r.outputs.map(o=>o.name).join("、")||"—"))))));
}
