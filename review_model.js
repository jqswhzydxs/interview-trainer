/* 日历日间隔复习。浏览器与 Node 共用，不依赖时钟、DOM 或网络。 */
(function(root,factory){
  const model=factory();
  if(typeof module==='object'&&module.exports)module.exports=model;
  else root.ReviewModel=model;
})(typeof globalThis!=='undefined'?globalThis:this,function(){
  'use strict';
  const INTERVALS=Object.freeze([1,2,4,7,15,30]);
  const ID=/^q-[a-zA-Z0-9-]{1,80}$/;
  const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
  function validDay(value){
    if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;
    const [y,m,d]=value.split('-').map(Number),date=new Date(Date.UTC(y,m-1,d));
    return y>=2000&&y<=9999&&date.getUTCFullYear()===y&&date.getUTCMonth()===m-1&&date.getUTCDate()===d;
  }
  function dayNumber(key){if(!validDay(key))throw Error('日期无效');return Date.parse(key+'T00:00:00Z')/86400000;}
  function addDays(key,n){
    if(!Number.isInteger(n))throw Error('间隔必须为整数');
    return new Date((dayNumber(key)+n)*86400000).toISOString().slice(0,10);
  }
  function distance(a,b){return dayNumber(b)-dayNumber(a);}
  function empty(){return {version:1,records:{}};}
  function normalize(input){
    const book=empty();
    if(!input||input.version!==1||!input.records||typeof input.records!=='object')return book;
    for(const [id,days] of Object.entries(input.records)){
      if(!ID.test(id)||!days||typeof days!=='object'||Array.isArray(days))continue;
      const clean={};
      for(const [date,record] of Object.entries(days)){
        if(!validDay(date)||!record||typeof record!=='object')continue;
        const r={};
        if(record.checked===true)r.checked=true;
        if(record.forgotten===true){r.forgotten=true;r.priorStatus=['weak','mastered'].includes(record.priorStatus)?record.priorStatus:'';}
        if(r.checked||r.forgotten)clean[date]=r;
      }
      if(Object.keys(clean).length)book.records[id]=clean;
    }
    return book;
  }
  function summary(book,id,today){
    if(!validDay(today))throw Error('日期无效');
    let count=0,firstDate=null,lastDate=null,nextDate=null,stage=0;
    const kinds={};
    const days=book.records[id]||{};
    for(const date of Object.keys(days).filter(d=>d<=today).sort()){
      const record=days[date];
      // 同日任何一次遗忘都回到短间隔；当天再背过也不会跳到更长阶段。
      if(record.forgotten&&firstDate){stage=0;nextDate=addDays(date,INTERVALS[0]);}
      if(!record.checked)continue;
      count++;lastDate=date;
      if(!firstDate){firstDate=date;nextDate=addDays(date,INTERVALS[0]);kinds[date]='first';}
      else if(record.forgotten){kinds[date]='relearn';}
      else if(nextDate<=date){stage=Math.min(stage+1,INTERVALS.length-1);nextDate=addDays(date,INTERVALS[stage]);kinds[date]='review';}
      else{kinds[date]='practice';}
      if(record.forgotten)kinds[date]='relearn';
    }
    return {count,firstDate,lastDate,nextDate,stage,kinds,
      due:!!nextDate&&nextDate<=today,overdueDays:nextDate&&nextDate<today?distance(nextDate,today):0,
      checkedToday:days[today]?.checked===true,forgottenToday:days[today]?.forgotten===true};
  }
  function replaceDay(book,id,date,record){
    if(!ID.test(id)||!validDay(date))throw Error('题目或日期无效');
    const days={...(book.records[id]||{})};
    if(record.checked||record.forgotten)days[date]=record;else delete days[date];
    const records={...book.records};
    if(Object.keys(days).length)records[id]=days;else delete records[id];
    return {version:1,records};
  }
  function checkin(book,id,date){
    if(book.records[id]?.[date]?.checked)return {book,changed:false};
    return {book:replaceDay(book,id,date,{...(book.records[id]?.[date]||{}),checked:true}),changed:true};
  }
  function undoCheckin(book,id,date){
    if(!book.records[id]?.[date]?.checked)return {book,changed:false};
    const record={...book.records[id][date]};delete record.checked;
    return {book:replaceDay(book,id,date,record),changed:true};
  }
  function forget(book,id,date,priorStatus=''){
    if(!summary(book,id,date).count||book.records[id]?.[date]?.forgotten)return {book,changed:false};
    return {book:replaceDay(book,id,date,{...(book.records[id]?.[date]||{}),forgotten:true,priorStatus}),changed:true};
  }
  function undoForget(book,id,date){
    if(!book.records[id]?.[date]?.forgotten)return {book,changed:false};
    const record={...book.records[id][date]};delete record.forgotten;delete record.priorStatus;
    return {book:replaceDay(book,id,date,record),changed:true};
  }
  function onDay(book,date){return Object.keys(book.records).filter(id=>book.records[id][date]?.checked);}
  function dates(book){return [...new Set(Object.values(book.records).flatMap(days=>Object.keys(days).filter(d=>days[d].checked)))].sort().reverse();}
  function merge(left,right){
    let result=normalize(left);
    for(const [id,days] of Object.entries(normalize(right).records)){
      for(const [date,record] of Object.entries(days)){
        const existing=result.records[id]?.[date]||{};
        result=replaceDay(result,id,date,{...record,...existing});
      }
    }
    return result;
  }
  return Object.freeze({INTERVALS,validDay,addDays,distance,empty,normalize,summary,checkin,undoCheckin,forget,undoForget,onDay,dates,merge});
});
