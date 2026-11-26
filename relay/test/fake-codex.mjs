import readline from 'node:readline';
const input=readline.createInterface({input:process.stdin});let deferred;
input.on('line',line=>{const message=JSON.parse(line);
  if(message.method==='initialize')process.stdout.write(JSON.stringify({id:message.id,result:{}})+'\n');
  if(message.method==='sample'){deferred=message.id;process.stdout.write(JSON.stringify({id:'approval_fixture',method:'item/commandExecution/requestApproval',params:{command:'unsafe'}})+'\n');}
  if(message.id==='approval_fixture')process.stdout.write(JSON.stringify({id:deferred,result:{denied:Boolean(message.error)}})+'\n');
});
