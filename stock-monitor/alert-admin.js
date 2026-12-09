(()=> {
"use strict";
const owner="sgkjeajk", repo="digital-tools", workflow="stock-monitor-telegram-alerts.yml";
const publicKey="MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEA06MdJKhfhjbRvfo3f7vjI9uRNbINzNAmSFCtpRZch6IWDGt3PWDogsB27szQC6+cRJN4IaCeHAQEpYMnOya6O5nbU/VcB4mnJckcjuU01JYSAevzbI4q4ZTpaKIPHMsHANbAltqVzCCQY7bknobVF1TyyALjzaI1C3vwspdwwYlKexbMvbQEnOGT4qONyJiuydVSAltUpG0fTj164Ih0X8eURv+QeXJnRBDEXRbBlqU/VkFuSyuPCAqJXdDx5mLpZjvVmZAWDbUU+M9oSONVlPp43pQri0RSKOZ/aNLfzZpZPPmFJZ85m9RNNhRIPF3pmIuB48yZTYsADqjxlNoEeMdEEWztaar1IA2kAFqRZnXglNMgE+yIWzPDAX4x5fgVGMpRue64ME8+iEnJdofDTGs5wlDZnEmow718MlpRaUtLdO8cMG6pwc8Cs9MJX7Kns2HSsFQ43+tT97BUeWbIqrORvn56Na3SyzRlX0KWDozvKrf0yQgb0VfVVt/L1SzdAgMBAAE=";
let token="";
const $=id=>document.getElementById(id);
const tell=(message,ok)=>{$("status").textContent=message;$("status").className="status "+(ok?"good":"bad");};
function bytes(value){return Uint8Array.from(atob(value),c=>c.charCodeAt(0));}
function base64(value){let s="";for(const b of value)s+=String.fromCharCode(b);return btoa(s);}
async function encryptedRequest(operation,data){
  if(!token)throw new Error("Connect GitHub first.");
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
    body:JSON.stringify({ref:"main",inputs:{operation:"admin",adminPayload:base64(new TextEncoder().encode(JSON.stringify(envelope)))}})
  });
  if(response.status!==204)throw new Error("GitHub rejected the request (HTTP "+response.status+"). Check the token’s Actions write access.");
}
async function run(button,operation,data,message){
  button.disabled=true;tell("Encrypting and submitting to GitHub Actions…",true);
  try{await encryptedRequest(operation,data);tell(message+" GitHub accepted the request. Check the Actions run for completion.",true);}
  catch(error){tell(error.message||"Request failed.",false);}
  finally{button.disabled=false;}
}
$("connect").onclick=async()=>{
  const candidate=$("ghToken").value.trim();$("ghToken").value="";
  if(!candidate){$("connection").textContent="Enter a GitHub token.";return;}
  try{
    const r=await fetch("https://api.github.com/repos/"+owner+"/"+repo,{headers:{Authorization:"Bearer "+candidate,Accept:"application/vnd.github+json"}});
    if(!r.ok)throw new Error("Token could not read this repository (HTTP "+r.status+").");
    token=candidate;$("connection").textContent="Connected for this tab. Token is held in memory only.";
  }catch(e){token="";$("connection").textContent=e.message;}
};
$("disconnect").onclick=()=>{token="";$("ghToken").value="";$("connection").textContent="Disconnected; token cleared from this tab.";tell("",true);};
$("saveRecipient").onclick=()=>run($("saveRecipient"),"recipient",{
  recipient_id:$("recipientId").value.trim(),
  chat_id:Number($("chatId").value),
  enabled:$("recipientEnabled").value
},"Recipient settings submitted.");
$("saveRule").onclick=()=>run($("saveRule"),"rule",{
  rule_id:$("ruleId").value.trim(),
  ticker:$("ticker").value.trim().toUpperCase(),
  threshold_pct:Number($("threshold").value),
  recipient_ids:$("recipientIds").value.split(",").map(x=>x.trim()).filter(Boolean),
  enabled:$("ruleEnabled").value
},"Alert settings submitted.");
$("testAll").onclick=()=>run($("testAll"),"test_all",{},"Test message request submitted.");
})();
