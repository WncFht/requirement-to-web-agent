const {chromium}=require(process.env.ARC_PLAYWRIGHT_PATH || 'playwright');
const {checkControls}=require('../web_template/scripts/ui_contract.cjs');
(async()=>{
 const b=await chromium.launch();
 try{
 const p=await b.newPage();p.setDefaultTimeout(1000);
 const base={source:'REQ-DEMO',quote:'Bookings is a link in Travel navigation.',name:'Bookings',roles:['link'],scope:{role:'navigation',name:'Travel'},navigation:true};
 const samples=[
 ['valid','<nav aria-label="Travel"><a href="/bookings">Bookings</a></nav>',base,true],
 ['renamed','<nav aria-label="Travel"><a href="/bookings">My bookings</a></nav>',base,false],
 ['duplicate','<nav aria-label="Travel"><a href="/a">Bookings</a><a href="/b">Bookings</a></nav>',base,false],
 ['wrong-role','<nav aria-label="Travel"><button>Bookings</button></nav>',base,false],
 ['fake-link','<nav aria-label="Travel"><button role="link">Bookings</button></nav>',base,false],
 ['empty-destination','<nav aria-label="Travel"><a href="#">Bookings</a></nav>',base,false],
 ['wrong-scope','<nav aria-label="Other"><a href="/bookings">Bookings</a></nav>',base,false],
 ['hidden','<nav aria-label="Travel"><a hidden href="/bookings">Bookings</a></nav>',base,false],
 ['permitted-button','<button>Continue</button>',{source:'REQ-OTHER',quote:'Activate Continue control.',name:'Continue',roles:['button','link']},true],
 ['valid-hash-route','<nav aria-label="Travel"><a href="#/bookings">Bookings</a></nav>',base,true],
 ];
 const results=[];
 for(const [name,html,contract,expected]of samples){await p.setContent(html);let passed=true,error;try{await checkControls(p,[contract]);}catch(e){passed=false;error=e.message;}results.push({name,expected,passed,error});if(passed!==expected)throw Error(name);}
 console.log(JSON.stringify(results.map(({name,expected,passed})=>({name,expected,passed}))));
 }finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
