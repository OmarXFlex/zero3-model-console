import {el,head,panel,button,badge,caption,icon,row} from "../ui.js";
import {importModel} from "../components/import-model.js";
import {statusName} from "./deployments.js";
export async function home(ctx){
 const [models,runs,d]=await Promise.all([ctx.get("/api/models"),ctx.get("/api/deployments"),ctx.get("/api/device")]);
 const metric=(name)=>panel(caption(name),el("strong",{class:"metric-value unavailable"},"—"),el("div",{class:"metric-track"}),caption("待接入监控接口"));
 const hero=panel(el("div",{class:"device-hero"},icon("device",45),el("div",{},el("h2",{},d.name||"ZERO 3W"),caption(d.target||"RK3566")),badge(d.online?"在线":"未连接",d.online?"live":"bad")));
 const steps=[["上传模型",()=>importModel(ctx,null,models),"plus"],["模型转换",()=>ctx.go("conversion"),"conversion"],["部署运行",()=>ctx.go("deployments"),"start"],["推理测试",()=>ctx.go("debug"),"debug"]];
 const flow=el("section",{class:"panel workflow"},steps.flatMap(([label,fn,key],i)=>[i?el("span",{class:"arrow","aria-hidden":"true"},"→"):null,el("button",{type:"button",onclick:fn},icon(key,36),label)]));
 const list=panel(el("h2",{},"模型列表 ("+models.length+")"),...models.slice(0,5).map(m=>el("div",{class:"entry"},el("strong",{},m.name+" "+m.version),row(...(m.backends||[]).map(k=>badge(k==="cpu"?"ONNX · CPU":"RKNN · NPU"))))),!models.length&&caption("尚无模型，请先上传。"),button("查看全部模型",()=>ctx.go("models"),"quiet"));
 const monitor=panel(el("h2",{},"运行监控"),el("strong",{class:"metric-value"},runs.filter(r=>r.status==="running").length+" 个运行中"),caption("部署实例 "+runs.length),...runs.slice(0,3).map(r=>row(r.name||"模型",badge(statusName(r.status),r.status==="running"?"live":""))),button("查看部署状态",()=>ctx.go("monitor"),"quiet"));
 const output=panel(el("h2",{},"推理结果"),el("div",{class:"placeholder"},icon("debug",36),el("strong",{},"原始张量调试"),caption("运行单样本后查看真实输入与输出；实时图像预览待接入。"),button("前往推理测试",()=>ctx.go("debug"),"primary")));
 return el("div",{class:"content"},head("ZERO 3W 模型部署平台",null,button("刷新",ctx.refresh,"","refresh")),el("div",{class:"dashboard-top"},hero,metric("CPU 使用率"),metric("NPU 使用率"),metric("内存使用率")),flow,el("div",{class:"dashboard-bottom"},list,monitor,output));
}
export async function monitor(ctx){
 const [runs,d]=await Promise.all([ctx.get("/api/deployments"),ctx.get("/api/device")]);
 return el("div",{class:"content"},head("推理监控","查看实际部署状态与推理日志。",button("刷新",ctx.refresh,"","refresh")),el("div",{class:"monitor-grid"},...["推理吞吐率","平均延迟","CPU / NPU 使用率","内存使用率"].map(k=>panel(caption(k),el("strong",{class:"metric-value unavailable"},"—"),caption("待接入监控接口")))),panel(el("h2",{},"部署实例"),...runs.map(r=>el("div",{class:"entry"},el("strong",{},r.name+" "+r.version),row(badge(statusName(r.status),r.status==="running"?"live":""),button("推理测试",()=>ctx.go("debug",{model:r.model_id,deployment:r.id}),"quiet"),button("查看日志",()=>ctx.go("logs",{model_id:r.model_id}),"quiet")))),!runs.length&&caption("尚无部署实例。"),caption("设备："+(d.online?"在线":"离线"))),panel(el("h2",{},"近期推理记录"),caption("当前通过日志接口查看记录；实时历史曲线待接入。"),button("打开运行日志",()=>ctx.go("logs",{stage:"debug"}),"primary")));
}
