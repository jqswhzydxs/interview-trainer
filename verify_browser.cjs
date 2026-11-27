/* 浏览器验收：node verify_browser.cjs [playwright模块目录] [Chrome路径] */
const fs=require('fs'), path=require('path'), assert=require('assert/strict');
const {pathToFileURL}=require('url');
const {chromium}=require(process.argv[2]||'playwright');
const out=path.join(__dirname,'_verification');fs.mkdirSync(out,{recursive:true});
const report={checks:[],errors:[],externalRequests:[]};
const check=(name,value=true)=>{assert(value,name);report.checks.push(name);};
(async()=>{
  const browser=await chromium.launch({executablePath:process.argv[3]||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
  try{
    const context=await browser.newContext({viewport:{width:1440,height:1000},permissions:['clipboard-read','clipboard-write']});
    const page=await context.newPage();
    page.setDefaultTimeout(6000);
    page.on('pageerror',e=>report.errors.push(e.message));
    page.on('request',r=>{if(/^https?:/.test(r.url()))report.externalRequests.push(r.url());});
    await page.goto(pathToFileURL(path.join(__dirname,'面试随机刷题.html')).href);
    await page.evaluate(()=>{localStorage.clear();});await page.reload();
    check('打开本地 file HTML，默认简历顺序学习',await page.locator('[data-mode="sequential"]').getAttribute('aria-pressed')==='true');
    check('初次打开不计学习次数',(await page.locator('#stats').textContent()).includes('今日主动查看 0 题'));
    await page.screenshot({path:path.join(out,'desktop.png'),fullPage:true});
    const first=await page.locator('#question').textContent();await page.locator('#next').click();
    const second=await page.locator('#question').textContent();check('顺序下一题',first!==second);
    await page.locator('#previous').click();check('顺序上一题',await page.locator('#question').textContent()===first);
    await page.locator('#toggle-answer').click();check('展开答案记录主动查看',(await page.locator('#stats').textContent()).includes('今日主动查看 1 题'));
    await page.reload();check('刷新恢复展开位置且不重复计数',(await page.locator('#question').textContent())===first&&(await page.locator('#stats').textContent()).includes('今日主动查看 1 题')&&await page.locator('#answer').isVisible());
    async function search(text){await page.locator('#search').fill(text);await page.waitForTimeout(220);}
    async function scope(name){await page.locator(`[data-scope="${name}"]`).click();}
    await search('SpringBoot里面有哪些重要的注解');await page.locator('#toggle-answer').click();
    const spring=await page.locator('#answer').textContent();
    check('Spring Boot 注解题完整且不串入下题',spring.includes('@ConfigurationPropertiesScan')&&spring.includes('@Bean')&&!spring.includes('springboot怎么开启事务'));
    check('列表与行内代码真实渲染',await page.locator('#answer .prose ul li').count()>=13&&await page.locator('#answer .prose code').count()>0);
    await page.screenshot({path:path.join(out,'spring-boot-desktop.png'),fullPage:true});
    // 同一题通过两个项目进入，必须使用同一状态。
    await search('J06');await scope('质管平台');const shared=await page.evaluate(()=>currentState().current);
    await page.locator('#toggle-answer').click();await page.locator('[data-status="weak"]').click();
    await scope('协同优化平台');check('跨项目共享待巩固状态',await page.evaluate(()=>currentState().current)===shared&&(await page.locator('#question-state').textContent())==='待巩固');
    await page.locator('#weak-only').check();check('待巩固筛选生效',await page.evaluate(()=>pool().every(q=>state.progress[q.id]?.status==='weak')));
    await page.locator('#toggle-answer').click();await page.locator('[data-status="mastered"]').click();
    await page.locator('#next').click();check('掌握后移出待巩固池并显示空状态',await page.locator('#empty').isVisible());
    await page.locator('#weak-only').uncheck();await scope('全部简历');await search('');
    await page.evaluate(()=>{changeFilter({topic:'S08',current:null});});
    check('动态路由缺口不混入普通分表题',await page.locator('#empty').isVisible()&&(await page.locator('#topic-overview').textContent()).includes('暂无专属原题'));
    await page.locator('#topic-overview button').filter({hasText:'C12'}).click();
    check('缺口前置入口保留自身知识点身份',(await page.locator('#topic-overview').textContent()).includes('C12 ThreadLocal')&&!await page.locator('#empty').isVisible());
    await page.evaluate(()=>changeFilter({topic:'G06',search:'',current:null}));
    check('RRF 专属题保持零题',await page.locator('#empty').isVisible());
    await page.evaluate(()=>changeFilter({topic:'',search:'NO_MATCH_没有这样的题_999'}));
    check('空搜索状态清晰',await page.locator('#empty').isVisible());
    await page.evaluate(()=>changeFilter({search:'35. 搜索插入位置',topic:'',current:null}));await page.locator('#toggle-answer').click();
    check('链接题名不伪造题面或答案',(await page.locator('#answer').textContent()).includes('原文只有链接题名'));
    await page.evaluate(()=>changeFilter({search:'',topic:'J08',mode:'random',current:null}));
    const count=await page.evaluate(()=>pool().length),seen=[];
    for(let i=0;i<count;i++){seen.push(await page.evaluate(()=>currentState().current));if(i<count-1)await page.locator('#next').click();}
    check('随机一轮不重复',new Set(seen).size===count&&count>1);
    await page.reload();check('随机队列与位置刷新恢复',await page.evaluate(()=>currentState().current)===seen[seen.length-1]);
    await page.locator('#next').click();check('下一轮明确提示',(await page.locator('#notice').textContent()).includes('开始第 2 轮'));
    await page.locator('[data-view="all"]').click();await page.locator('#module-panel summary').click();
    check('全部题库保留十二个模块',await page.locator('[data-module]').count()===13);
    await page.locator('[data-module="db"]').click();await page.locator('#frequency').selectOption('high');
    check('模块频率组合筛选',await page.evaluate(()=>pool().every(q=>q.c==='db'&&q.f==='high')));
    await page.locator('#frequency').selectOption('unrated');
    check('未分级可筛选',await page.evaluate(()=>pool().every(q=>q.f==='unrated')));
    await page.locator('[data-view="resume"]').click();
    const before=await page.evaluate(()=>currentState().current);await page.keyboard.press('Alt+ArrowRight');
    check('键盘切题可用',await page.evaluate(()=>currentState().current)!==before);
    await page.keyboard.press('Alt+a');check('键盘展开答案可用',await page.locator('#answer').isVisible());
    // Markdown 安全和结构回归，使用实际渲染器。
    const renderer=await page.evaluate(()=>{
      const fixture='## 标题\n\n**加粗**、`@Bean`\n\n1. 第一项\n   - 内层甲\n     - 内层乙\n2. 第二项\n\n```java\nclass Test {\n    void run() {}\n}\n```\n\n| 名称 | 值 |\n| --- | --- |\n| A | B |\n\n<script>window.PWNED=1</script>\n<img src=x onerror="window.PWNED=1">\n\n[x](javascript:alert(1))';
      const rendered=markdown(fixture);rendered.id='fixture';$('answer').append(rendered);
      return {nested:rendered.querySelectorAll('ol>li>ul>li>ul>li').length,table:rendered.querySelectorAll('.table-wrap table').length,code:rendered.querySelector('pre code').textContent,unsafe:rendered.querySelectorAll('script,img,iframe,[onerror],a[href^="javascript:"]').length,pwned:window.PWNED};
    });
    check('嵌套列表、表格、代码缩进保留',renderer.nested===1&&renderer.table===1&&renderer.code.includes('    void run()'));
    check('HTML 脚本和危险链接不执行',renderer.unsafe===0&&!renderer.pwned);
    await page.locator('#fixture .code-head button').click();check('代码复制反馈可用',await page.locator('#fixture .code-head button').textContent()==='已复制');
    // 逐题解析全部来源，防止罕见 Markdown 语法令整个答案崩溃。
    const parsed=await page.evaluate(()=>{let n=0;for(const q of BANK)for(const s of q.sources)if(s.markdown){markdown(s.markdown);n++;}return n;});check(`全部 ${parsed} 份非空答案完成 Markdown 解析`);
    await page.evaluate(()=>{changeFilter({mode:'sequential',topic:'',search:'SpringBoot里面有哪些重要的注解',scope:'全部简历',current:null});viewAnswer();});
    await page.setViewportSize({width:390,height:844});await page.reload();
    check('手机目录默认折叠',!await page.locator('#catalog-panel').evaluate(e=>e.open));
    await page.locator('#catalog-panel>summary').click();check('手机目录可展开',await page.locator('#catalog-panel').evaluate(e=>e.open));
    await page.locator('#catalog-panel>summary').click();
    await page.screenshot({path:path.join(out,'spring-boot-mobile.png'),fullPage:true});
    for(const width of [375,390,768,1024,1440]){await page.setViewportSize({width,height:900});check(`${width}px 页面无横向溢出`,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));}
    await page.setViewportSize({width:375,height:812});
    await page.evaluate(()=>{const d=markdown('| A | B | C |\n| --- | --- | --- |\n|'+('long'.repeat(60))+'| X | Y |\n\n```sql\nSELECT '+('x,'.repeat(100))+'\n```');d.id='wide-fixture';$('answer').append(d);});
    check('代码表格仅在内部滚动',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth&&[...document.querySelectorAll('#wide-fixture pre,#wide-fixture .table-wrap')].every(e=>e.scrollWidth>e.clientWidth)));
    await page.locator('#search').focus();check('键盘焦点可见',await page.locator('#search').evaluate(e=>getComputedStyle(e).outlineStyle!=='none'));
    await page.emulateMedia({reducedMotion:'reduce'});check('支持减少动态效果',await page.locator('#toggle-answer').evaluate(e=>getComputedStyle(e).transitionDuration==='0s'));
    check('浏览器无脚本错误',report.errors.length===0);check('没有联网请求',report.externalRequests.length===0);
    await context.close();
    // localStorage 禁用时仍可正常学习。
    const blocked=await browser.newContext();const bp=await blocked.newPage();await bp.addInitScript(()=>Object.defineProperty(window,'localStorage',{get(){throw Error('blocked');}}));await bp.goto(pathToFileURL(path.join(__dirname,'面试随机刷题.html')).href);
    check('本地存储不可用时有提示且页面可用',await bp.locator('#storage-error').isVisible()&&(await bp.locator('#question').textContent()).length>0);await blocked.close();
    report.result='PASS';
  }catch(e){report.result='FAIL';report.failure=e.stack;throw e;}
  finally{fs.writeFileSync(path.join(out,'browser-validation.json'),JSON.stringify(report,null,2));await browser.close();console.log(JSON.stringify(report,null,2));}
})();
