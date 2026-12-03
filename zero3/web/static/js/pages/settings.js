import {backendLabel,badge,button,caption,el,head,panel,row} from "../ui.js";
export async function settings(ctx){
  const d=await ctx.get("/api/device");
  let env=null, err="";
  try{env=await ctx.get("/api/conversions/environment");}catch(e){if(ctx.signal.aborted)throw e;err=e.message;}
  const pair=(k,v)=>el("div",{class:"settings-row"},el("span",{},k),el("span",{},v));
  const stage=k=>env?.stages?.[k]?.ready?badge("就绪","live"):badge("未就绪","bad");
  const device=panel(el("h2",{},"设备信息"),pair("设备名称",d.name||"—"),pair("连接状态",badge(d.online?"在线":"未连接",d.online?"live":"bad")),pair("目标平台",d.target||"—"),pair("数据集目录",d.dataset_root||"—"),d.error&&caption(d.error));
  const runtime=panel(el("h2",{},"运行环境"),pair("可用推理后端",row(...(d.backends||[]).map(k=>badge(backendLabel(k))))),pair("ONNX 导出",stage("onnx")),pair("RKNN 编译",stage("rknn")),err&&caption(err),caption("运行库版本与运行时安装配置待接口接入。"));
  const service=panel(el("h2",{},"API 服务"),pair("当前服务地址",location.origin),pair("认证方式","HTTP Basic"),caption("服务端口、跨域和服务启停由部署环境管理；当前界面不提供更改。"));
  const logs=panel(el("h2",{},"日志管理"),caption("查看模型导入、部署、推理及转换事件。"),button("查看运行日志",()=>ctx.go("logs"),"outline-green","logs"),caption("日志级别及保留周期设置待接口接入。"));
  const docs=panel(el("h2",{},"界面与帮助"),pair("界面主题","浅色"),pair("语言","简体中文"),el("a",{href:"https://github.com/OmarXFlex/zero3-model-console/blob/main/docs/user-guide.md",target:"_blank",rel:"noopener"},"查看项目使用手册"),caption("系统配置目前只读，避免未实现的保存操作。"));
  return el("div",{class:"content settings-view"},head("系统设置","查看设备信息、运行环境和服务配置。",button("刷新状态",ctx.refresh,"","refresh")),el("div",{class:"settings-grid"},device,runtime,service,logs,docs));
}
