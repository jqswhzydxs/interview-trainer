const assert=require('node:assert/strict');
const R=require('./review_model.js');
let checks=0;
function test(name,fn){fn();checks++;console.log('PASS '+name);}
const id='q-test';
function checked(book,date){return R.checkin(book,id,date).book;}
test('初次打卡安排明天，重复点击不重复计数',()=>{
  let b=checked(R.empty(),'2026-11-23');const same=R.checkin(b,id,'2026-11-23');
  assert.equal(same.changed,false);assert.equal(R.summary(b,id,'2026-11-23').count,1);assert.equal(R.summary(b,id,'2026-11-23').nextDate,'2026-11-24');
});
test('有效复习按相邻的 1、2、4、7、15、30 天推进，末阶段重复 30 天',()=>{
  let b=R.empty();const days=['2026-11-23','2026-11-24','2026-11-26','2026-11-30','2026-12-07','2026-12-22','2027-01-21'];
  const next=['2026-11-24','2026-11-26','2026-11-30','2026-12-07','2026-12-22','2027-01-21','2027-02-20'];
  days.forEach((d,i)=>{b=checked(b,d);assert.equal(R.summary(b,id,d).nextDate,next[i]);});
});
test('提前练习只增加当天打卡，不推迟原计划、不跳阶段',()=>{
  let b=checked(checked(R.empty(),'2026-11-23'),'2026-11-24');b=checked(b,'2026-11-25');
  const s=R.summary(b,id,'2026-11-25');assert.equal(s.nextDate,'2026-11-26');assert.equal(s.stage,1);assert.equal(s.kinds['2026-11-25'],'practice');assert.equal(s.count,3);
});
test('逾期按实际复习日期安排下一次，不补算错过的次数',()=>{
  let b=checked(R.empty(),'2026-11-23');assert.equal(R.summary(b,id,'2026-11-28').overdueDays,4);
  b=checked(b,'2026-11-28');const s=R.summary(b,id,'2026-11-28');assert.equal(s.count,2);assert.equal(s.nextDate,'2026-11-30');assert.equal(s.stage,1);
});
test('遗忘不计打卡，短间隔重启；同日重新背过仍安排明天',()=>{
  let b=checked(checked(R.empty(),'2026-11-23'),'2026-11-24');b=R.forget(b,id,'2026-11-26','mastered').book;
  assert.equal(R.summary(b,id,'2026-11-26').count,2);assert.equal(R.summary(b,id,'2026-11-26').nextDate,'2026-11-27');
  b=checked(b,'2026-11-26');const s=R.summary(b,id,'2026-11-26');assert.equal(s.stage,0);assert.equal(s.count,3);assert.equal(s.nextDate,'2026-11-27');assert.equal(s.kinds['2026-11-26'],'relearn');
});
test('当天打卡后又遗忘也重置明天，不出现一日两次打卡',()=>{
  let b=checked(checked(R.empty(),'2026-11-23'),'2026-11-24');b=R.forget(b,id,'2026-11-24').book;
  assert.equal(R.summary(b,id,'2026-11-24').nextDate,'2026-11-25');assert.equal(R.onDay(b,'2026-11-24').length,1);
});
test('撤销今日复习恢复原到期日，撤销首次打卡移出计划',()=>{
  let b=checked(checked(R.empty(),'2026-11-23'),'2026-11-24');b=R.undoCheckin(b,id,'2026-11-24').book;
  assert.equal(R.summary(b,id,'2026-11-24').nextDate,'2026-11-24');assert.equal(R.summary(b,id,'2026-11-24').count,1);
  b=R.undoCheckin(b,id,'2026-11-23').book;assert.equal(R.summary(b,id,'2026-11-24').nextDate,null);
});
test('撤销遗忘恢复长间隔，保留独立的当天打卡',()=>{
  let b=checked(checked(R.empty(),'2026-11-23'),'2026-11-24');b=R.forget(b,id,'2026-11-24').book;b=R.undoForget(b,id,'2026-11-24').book;
  assert.equal(R.summary(b,id,'2026-11-24').nextDate,'2026-11-26');assert.equal(R.summary(b,id,'2026-11-24').count,2);
});
test('日历日跨月、跨年、闰年和夏令时边界正确',()=>{
  assert.equal(R.addDays('2026-12-31',1),'2027-01-01');assert.equal(R.addDays('2028-02-28',1),'2028-02-29');assert.equal(R.addDays('2026-03-08',1),'2026-03-09');assert.equal(R.distance('2026-03-08','2026-03-09'),1);assert.equal(R.validDay('2026-02-30'),false);
});
test('每日记录长期保留、同题复用身份、合并导入幂等',()=>{
  let b=checked(R.empty(),'2025-01-01');b=checked(b,'2026-11-23');const merged=R.merge(b,b);
  assert.equal(R.summary(merged,id,'2026-11-23').count,2);assert.equal(R.onDay(merged,'2025-01-01').length,1);assert.deepEqual(R.dates(merged),['2026-11-23','2025-01-01']);
});
test('拒绝非法日期与原型键，未来记录不污染今天统计',()=>{
  const b=R.normalize(JSON.parse('{"version":1,"records":{"__proto__":{"2026-11-23":{"checked":true}},"q-test":{"2026-02-30":{"checked":true},"2026-11-25":{"checked":true}}}}'));
  assert.equal(Object.keys(b.records).length,1);assert.equal(R.summary(b,id,'2026-11-23').count,0);assert.equal({}.checked,undefined);
});
console.log(`${checks} review model checks passed`);
