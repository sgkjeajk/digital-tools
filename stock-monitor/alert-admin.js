(()=> {
"use strict";
const owner="sgkjeajk", repo="digital-tools", workflow="stock-monitor-telegram-alerts.yml";
const publicKey="MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEA06MdJKhfhjbRvfo3f7vjI9uRNbINzNAmSFCtpRZch6IWDGt3PWDogsB27szQC6+cRJN4IaCeHAQEpYMnOya6O5nbU/VcB4mnJckcjuU01JYSAevzbI4q4ZTpaKIPHMsHANbAltqVzCCQY7bknobVF1TyyALjzaI1C3vwspdwwYlKexbMvbQEnOGT4qONyJiuydVSAltUpG0fTj164Ih0X8eURv+QeXJnRBDEXRbBlqU/VkFuSyuPCAqJXdDx5mLpZjvVmZAWDbUU+M9oSONVlPp43pQri0RSKOZ/aNLfzZpZPPmFJZ85m9RNNhRIPF3pmIuB48yZTYsADqjxlNoEeMdEEWztaar1IA2kAFqRZnXglNMgE+yIWzPDAX4x5fgVGMpRue64ME8+iEnJdofDTGs5wlDZnEmow718MlpRaUtLdO8cMG6pwc8Cs9MJX7Kns2HSsFQ43+tT97BUeWbIqrORvn56Na3SyzRlX0KWDozvKrf0yQgb0VfVVt/L1SzdAgMBAAE=";
let token="", recipients=[], rules=[], editingRecipientId=null, editingRuleId=null;
const $=id=>document.getElementById(id);
const tell=(message,ok)=>{$("status").textContent=message;$("status").className="status "+(ok?"good":"bad");};
function bytes(value){return Uint8Array.from(atob(value),c=>c.charCodeAt(0));}
function base64(value){let s="";for(const b of value)s+=String.fromCharCode(b);return btoa(s);}
function requestId(){return crypto.randomUUID().replace(/-/g,"");}
function requireToken(){if(!token)throw new Error("Connect GitHub first.");}
async function encryptRequest(operation,data,request_id){
  requireToken();
  const key=await crypto.subtle.importKey("spki",bytes(publicKey),{name:"RSA-OAEP",hash:"SHA-256"},false,["encrypt"]);
  const clear=new TextEncoder().encode(JSON.stringify({operation,data}));
  const aes=await crypto.subtle.generateKey({name:"AES-GCM",length:256},true,["encrypt"]);
  const iv=crypto.getRandomValues(new Uint8Array(12));
  const ciphertext=await crypto.subtle.encrypt({name:"AES-GCM",iv},aes,clear);
  const aesRaw=await crypto.subtle.exportKey("raw",aes);
  const encryptedKey=await crypto.subtle.encrypt({name:"RSA-OAEP"},key,aesRaw);
  const envelope={key:base64(new Uint8Array(encryptedKey)),iv:base64(iv),data:base64(new Uint8Array(ciphertext))};
  const response=await fetch("https://api.github.com/repos/"+owner+"/"+repo+"/actions/workflows/"+workflow+"/dispatches",{
    method:"POST",headers:{Accept:"application/vnd.github+json",Authorization:"Bearer "+token,"X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json"},
    body:JSON.stringify({ref:"main",inputs:{operation:"admin",requestId:request_id,adminPayload:base64(new TextEncoder().encode(JSON.stringify(envelope)))}})
  });
  if(response.status!==204)throw new Error("GitHub rejected the request (HTTP "+response.status+"). Check the token’s Actions write access.");
}
async function waitForRun(id){
  const expected="Telegram alert admin "+id;
  const url="https://api.github.com/repos/"+owner+"/"+repo+"/actions/workflows/"+workflow+"/runs?per_page=20";
  for(let attempt=0;attempt<45;attempt++){
    requireToken();
    const response=await fetch(url,{headers:{Authorization:"Bearer "+token,Accept:"application/vnd.github+json"}});
    if(!response.ok)throw new Error("Could not check the save workflow (HTTP "+response.status+").");
    const payload=await response.json();
    const run=(payload.workflow_runs||[]).find(item=>item.display_title===expected);
    if(run&&run.status==="completed"){
      if(run.conclusion==="success")return run;
      throw new Error("GitHub Actions could not save this alert ("+(run.conclusion||"failed")+"). Open the run: "+run.html_url);
    }
    await new Promise(resolve=>setTimeout(resolve,1500));
  }
  throw new Error("GitHub Actions is still processing this save. Check the Telegram alerts workflow, then load the saved list.");
}
async function createResponseSession(){
  const pair=await crypto.subtle.generateKey({name:"RSA-OAEP",modulusLength:2048,publicExponent:new Uint8Array([1,0,1]),hash:"SHA-256"},true,["encrypt","decrypt"]);
  const spki=await crypto.subtle.exportKey("spki",pair.publicKey);
  return {privateKey:pair.privateKey,publicKey:base64(new Uint8Array(spki))};
}
async function waitForResponse(id,privateKey){
  const url="https://api.github.com/repos/"+owner+"/"+repo+"/contents/stock-monitor/alerts/admin-state-response.json?ref=admin-response-"+id;
  for(let attempt=0;attempt<12;attempt++){
    requireToken();
    const response=await fetch(url,{headers:{Authorization:"Bearer "+token,Accept:"application/vnd.github+json"}});
    if(response.ok){
      const file=await response.json();
      const envelope=JSON.parse(new TextDecoder().decode(bytes(file.content.replace(/\s/g,""))));
      const rawAes=await crypto.subtle.decrypt({name:"RSA-OAEP"},privateKey,bytes(envelope.key));
      const aes=await crypto.subtle.importKey("raw",rawAes,{name:"AES-GCM"},false,["decrypt"]);
      const clear=await crypto.subtle.decrypt({name:"AES-GCM",iv:bytes(envelope.iv)},aes,bytes(envelope.data));
      return JSON.parse(new TextDecoder().decode(clear));
    }
    if(response.status!==404)throw new Error("Could not load the encrypted saved list (HTTP "+response.status+").");
    await new Promise(resolve=>setTimeout(resolve,1000));
  }
  throw new Error("GitHub Actions has not returned the saved list yet. Wait a little, then load it again.");
}
async function cleanupResponse(id){
  const response=await fetch("https://api.github.com/repos/"+owner+"/"+repo+"/actions/workflows/"+workflow+"/dispatches",{
    method:"POST",headers:{Accept:"application/vnd.github+json",Authorization:"Bearer "+token,"X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json"},
    body:JSON.stringify({ref:"main",inputs:{operation:"cleanup",requestId:id}})
  });
  return response.status===204;
}
function setState(state){recipients=Array.isArray(state.recipients)?state.recipients:[];rules=Array.isArray(state.rules)?state.rules:[];renderLists();}
function makeButton(label,onClick){
  const button=document.createElement("button");button.type="button";button.className="secondary";button.textContent=label;button.addEventListener("click",onClick);return button;
}
function addEmpty(container,message){const p=document.createElement("p");p.className="empty";p.textContent=message;container.appendChild(p);}
function renderLists(){
  const recipientList=$("recipientList"),ruleList=$("ruleList");
  recipientList.replaceChildren();ruleList.replaceChildren();
  if(!recipients.length)addEmpty(recipientList,"No Telegram recipients are configured yet.");
  for(const row of recipients){
    const item=document.createElement("div");item.className="list-row";
    const details=document.createElement("p");details.textContent=row.recipient_id+" · Chat ID "+row.chat_id+" · "+(row.enabled==="Y"?"Enabled":"Disabled");
    item.append(details,makeButton("Edit",()=>editRecipient(row)));recipientList.appendChild(item);
  }
  if(!rules.length)addEmpty(ruleList,"No percentage alerts are configured yet.");
  for(const row of rules){
    const item=document.createElement("div");item.className="list-row";
    const details=document.createElement("p");details.textContent=row.rule_id+" · "+row.ticker+" · "+row.threshold_pct+"% · Recipients: "+row.recipient_ids.join(", ")+" · "+(row.enabled==="Y"?"Enabled":"Disabled");
    item.append(details,makeButton("Edit",()=>editRule(row)));ruleList.appendChild(item);
  }
}
function editRecipient(row){
  editingRecipientId=row.recipient_id;$("recipientId").value=row.recipient_id;$("chatId").value=String(row.chat_id);$("recipientEnabled").value=row.enabled;
  $("saveRecipient").textContent="Update recipient";$("cancelRecipientEdit").hidden=false;$("recipientId").focus();
}
function clearRecipientEdit(){
  editingRecipientId=null;$("recipientId").value="";$("chatId").value="";$("recipientEnabled").value="Y";
  $("saveRecipient").textContent="Save recipient";$("cancelRecipientEdit").hidden=true;
}
function editRule(row){
  editingRuleId=row.rule_id;$("ruleId").value=row.rule_id;$("ticker").value=row.ticker;$("threshold").value=String(row.threshold_pct);
  $("recipientIds").value=row.recipient_ids.join(",");$("ruleEnabled").value=row.enabled;
  $("saveRule").textContent="Update alert";$("cancelRuleEdit").hidden=false;$("ruleId").focus();
}
function clearRuleEdit(){
  editingRuleId=null;$("ruleId").value="";$("ticker").value="";$("threshold").value="";$("recipientIds").value="";$("ruleEnabled").value="Y";
  $("saveRule").textContent="Save alert";$("cancelRuleEdit").hidden=true;
}
async function saveAndRefresh(operation,data,successMessage){
  const id=requestId(),session=await createResponseSession();
  data.response_public_key=session.publicKey;
  await encryptRequest(operation,data,id);
  tell("Request submitted securely. Checking GitHub Actions…",true);
  await waitForRun(id);
  const state=await waitForResponse(id,session.privateKey);
  setState(state);
  const cleaned=await cleanupResponse(id);
  tell(cleaned?successMessage:successMessage+" Temporary encrypted response cleanup was not queued; the saved settings are still updated.",true);
}
async function run(button,work){
  button.disabled=true;
  try{await work();}
  catch(error){tell(error.message||"Request failed.",false);}
  finally{button.disabled=false;}
}
$("connect").onclick=async()=>{
  const candidate=$("ghToken").value.trim();$("ghToken").value="";
  if(!candidate){$("connection").textContent="Enter a GitHub token.";return;}
  try{
    const response=await fetch("https://api.github.com/repos/"+owner+"/"+repo,{headers:{Authorization:"Bearer "+candidate,Accept:"application/vnd.github+json"}});
    if(!response.ok)throw new Error("Token could not read this repository (HTTP "+response.status+").");
    token=candidate;$("connection").textContent="Connected for this tab. Token is held in memory only.";
  }catch(error){token="";$("connection").textContent=error.message;}
};
$("disconnect").onclick=()=>{
  token="";$("ghToken").value="";recipients=[];rules=[];renderLists();clearRecipientEdit();clearRuleEdit();
  $("connection").textContent="Disconnected; token cleared from this tab.";tell("",true);
};
$("refreshConfig").onclick=()=>run($("refreshConfig"),async()=>{
  const id=requestId(),session=await createResponseSession();
  await encryptRequest("list",{response_public_key:session.publicKey},id);
  tell("Request submitted securely. Checking GitHub Actions…",true);
  await waitForRun(id);
  setState(await waitForResponse(id,session.privateKey));
  const cleaned=await cleanupResponse(id);
  tell(cleaned?"Saved recipients and alerts loaded.":"Saved list loaded. Temporary encrypted response cleanup is still pending.",true);
});
$("saveRecipient").onclick=()=>run($("saveRecipient"),async()=>{
  await saveAndRefresh("recipient",{
    recipient_id:$("recipientId").value.trim(),chat_id:Number($("chatId").value),enabled:$("recipientEnabled").value,
    replace_recipient_id:editingRecipientId
  }, "Recipient saved; the configured list is up to date.");
  clearRecipientEdit();
});
$("cancelRecipientEdit").onclick=clearRecipientEdit;
$("saveRule").onclick=()=>run($("saveRule"),async()=>{
  const threshold=Number($("threshold").value);
  if(!Number.isFinite(threshold)||threshold<=-100||threshold>=100||threshold===0)throw new Error("Enter a threshold greater than -100 and less than 100; use a negative value for drawdown or a positive value for gains.");
  const recipient_ids=$("recipientIds").value.split(",").map(value=>value.trim()).filter(Boolean).map(value=>recipients.find(row=>row.recipient_id.toLowerCase()===value.toLowerCase())?.recipient_id||value);
  await saveAndRefresh("rule",{
    rule_id:$("ruleId").value.trim(),ticker:$("ticker").value.trim().toUpperCase(),threshold_pct:threshold,
    recipient_ids,enabled:$("ruleEnabled").value,replace_rule_id:editingRuleId
  },"Alert saved; the configured list is up to date.");
  clearRuleEdit();
});
$("cancelRuleEdit").onclick=clearRuleEdit;
$("sendMyChatId").onclick=async()=>{
  const button=$("sendMyChatId"),output=$("idLookupStatus");
  button.disabled=true;output.textContent="Requesting your ID from @StkrefBot…";
  try{
    requireToken();
    const response=await fetch("https://api.github.com/repos/"+owner+"/"+repo+"/actions/workflows/stock-monitor-telegram-recipient.yml/dispatches",{
      method:"POST",headers:{Accept:"application/vnd.github+json",Authorization:"Bearer "+token,"X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json"},
      body:JSON.stringify({ref:"main",inputs:{revealChatId:"true"}})
    });
    if(response.status!==204)throw new Error("GitHub rejected the request (HTTP "+response.status+"). Check the token’s Actions write access.");
    output.textContent="Request accepted. Open your @StkrefBot chat; your ID will be sent there if you previously sent /start or Hello.";
  }catch(error){output.textContent=error.message||"ID lookup request failed.";}
  finally{button.disabled=false;}
};
$("testAll").onclick=()=>run($("testAll"),async()=>{
  const id=requestId();
  await encryptRequest("test_all",{},id);
  tell("Test request submitted. Checking GitHub Actions…",true);
  await waitForRun(id);
  tell("Test delivery completed successfully.",true);
});
})();