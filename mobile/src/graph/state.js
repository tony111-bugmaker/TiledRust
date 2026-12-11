// 节点图数据字典（从 trigger_graph.html 移植，语义完全一致）
export const TYPE_DEFS = {
  unitAdd:           { label:'生成单位', hint:'刷兵 / 生成单位', props:['spawnUnits','team','warmup','repeatDelay'] },
  unitDetect:        { label:'检测单位', hint:'检测区域内单位数量，满足条件后触发', props:['unitType','minUnits','maxUnits','team','includeIncomplete'] },
  unitRemove:        { label:'移除单位', hint:'清空矩形内的单位', props:['team','activatedBy','resetActivationAfter'] },
  changeCredits:     { label:'修改资金', hint:'给某队加钱或直接设值', props:['add','set','team'] },
  move:              { label:'单位移动', hint:'移动到 point 锚点', props:['target','team','delay'] },
  point:             { label:'坐标锚点', hint:'靠对象 name 与坐标', props:[] },
  basic:             { label:'通用事件', hint:'全局播报 / 通用调度', props:['globalMessage','globalMessage_delayPerChar','globalMessage_textColor'] },
  camera_pan:        { label:'镜头平移', hint:'开场镜头平移', props:['index','delay'] },
  rotate:            { label:'旋转单位', hint:'起始朝向', props:['dir','team'] },
  moveCamera:        { label:'移动镜头', hint:'把镜头移到该对象', props:['delay','activatedBy'] },
  objective:         { label:'任务目标', hint:'目标文字 / 全局播报', props:['text','globalMessage'] },
  set_team:          { label:'设置队伍', hint:'改变单位所属队伍', props:['team','unitType'] },
  ai_allow_full_use: { label:'AI 全权', hint:'允许 AI 完全使用', props:['team','disabledAI'] },
  team_info:         { label:'队伍配置', hint:'初始资金 / 结盟组 / AI 难度', props:['team','credits','allyGroup','ai','lockAiDifficulty'] },
  map_info:          { label:'地图设置', hint:'全局模式 / 迷雾 / 简报 / 胜负', props:['type','introText','fog','winCondition','loseCondition'] },
  mapText:           { label:'地图文字', hint:'在地图上显示文字', props:['text','textColor','textSize','showOnMap'] },
  info:              { label:'说明信息', hint:'纯说明节点（导入默认跳过）', props:['text'] },
};
export const TRIGGER_TYPES = Object.keys(TYPE_DEFS);
export const COMMON_PROPS = [
  'team','warmup','delay','repeatDelay','resetActivationAfter',
  'activatedBy','deactivatedBy','allToActivate','whenActivatedIds',
  'globalMessage','globalMessage_delayPerChar','globalMessage_textColor'
];
export const PROP_DEFS = {
  id:{label:'触发器 ID',desc:'被引用的标识',eg:'3'}, team:{label:'作用队伍',desc:'数字/-1/-2/none',eg:'1'},
  spawnUnits:{label:'生成单位',desc:'单位内部名，可写 *数量',eg:'heavyTank*10, builder*2'},
  unitType:{label:'单位类型',desc:'要检测的单位内部名',eg:'mammoth'},
  minUnits:{label:'最少单位数',desc:'达到才触发',eg:'2'}, maxUnits:{label:'最多单位数',desc:'数量上限',eg:'5'},
  includeIncomplete:{label:'计入未完工',desc:'true/false',eg:'true'},
  add:{label:'资金增量',desc:'可为负',eg:'1000'}, set:{label:'设为资金',desc:'直接设值',eg:'120000'},
  credits:{label:'初始资金',desc:'开局资金',eg:'120000'}, target:{label:'目标锚点名',desc:'点对象 name',eg:'attack_point'},
  warmup:{label:'预热时间',desc:'如 30s',eg:'30s'}, delay:{label:'单次延迟',desc:'如 0.1s',eg:'0.1s'},
  repeatDelay:{label:'重复间隔',desc:'如 60s',eg:'60s'}, resetActivationAfter:{label:'复位时间',desc:'如 0.5s',eg:'0.5s'},
  activatedBy:{label:'由…激活',desc:'逗号分隔 id',eg:'A,Q,W'}, deactivatedBy:{label:'停用于',desc:'逗号分隔 id',eg:'C,E'},
  allToActivate:{label:'需全部满足',desc:'true/false',eg:'false'},
  whenActivatedIds:{label:'激活后通知',desc:'id 列表（社区常错拼 whenActivatedlds）',eg:'2,3'},
  alsoActivate:{label:'顺带激活',desc:'由连线管理',eg:'2,3'},
  globalMessage:{label:'全局播报',desc:'左上角文字',eg:'敌军来袭！'},
  globalMessage_delayPerChar:{label:'逐字速度',desc:'0.1s/slow',eg:'0.1s'},
  globalMessage_textColor:{label:'播报颜色',desc:'red/#00FFFF',eg:'red'},
  text:{label:'文本内容',desc:'\\n 换行',eg:'坚守这里'}, textColor:{label:'文字颜色',desc:'red/#RRGGBB',eg:'#00FFFF'},
  textSize:{label:'文字字号',desc:'8~16',eg:'14'}, showOnMap:{label:'地图可见',desc:'true/false',eg:'true'},
  type:{label:'地图模式',desc:'skirmish/mission/survival/challenge/endless',eg:'mission'},
  introText:{label:'开局简报',desc:'\\n 换行',eg:'摧毁敌方基地'}, fog:{label:'战争迷雾',desc:'map/los/NONE',eg:'los'},
  winCondition:{label:'胜利条件',desc:'none/commandCenter/mainBuildings',eg:'mainBuildings'},
  loseCondition:{label:'失败条件',desc:'同胜利条件',eg:'allUnitsAndBuildings'},
  allyGroup:{label:'结盟组',desc:'同组互为盟友',eg:'0'}, ai:{label:'AI 类型',desc:'如 survival',eg:'survival'},
  lockAiDifficulty:{label:'锁定 AI 难度',desc:'数字',eg:'6'}, disabledAI:{label:'禁用 AI',desc:'true/false',eg:'false'},
  index:{label:'镜头顺序',desc:'序号',eg:'1'}, dir:{label:'旋转角度',desc:'度',eg:'90'},
};
export const TYPE_COLORS = {
  unitDetect:'#2f6ea8', unitAdd:'#2f8f52', unitRemove:'#a04040', changeCredits:'#9a8a30',
  move:'#6a4fa0', point:'#3a7a7a', basic:'#555', camera_pan:'#4a6a8a', rotate:'#6a4a6a',
  moveCamera:'#3a6a6a', objective:'#8a6a2a', set_team:'#5a4a8a', ai_allow_full_use:'#4a5a4a',
  team_info:'#5a5a3a', map_info:'#3a4a5a', mapText:'#3a3a3a', info:'#444',
};
export const EDGE_COLORS = { alsoActivate:'#57c878', whenActivatedIds:'#5a8ad0', deactivatedBy:'#d05a5a' };
export const EDGE_LABELS = { alsoActivate:'激活', whenActivatedIds:'前置', deactivatedBy:'停用' };
export const LINK_PROPS = ['alsoActivate','whenActivatedIds','deactivatedBy'];

export function typeLabel(t) { return (TYPE_DEFS[t]?.label) || t; }
export function propLabel(k) { return PROP_DEFS[k]?.label || k; }
export function typeProps(t) { return TYPE_DEFS[t]?.props || []; }
export function summaryKeysFor(t) {
  const keys = typeProps(t).slice();
  for (const k of COMMON_PROPS) if (!keys.includes(k)) keys.push(k);
  return keys;
}
export function escapeHtml(s) {
  return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}
export function nodeColor(n) { return TYPE_COLORS[n.type] || '#555'; }
