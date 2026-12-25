'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../frontend/workbench/display-preferences.js'),'utf8');
const cases=[
 ['1.005',2,true,'1.01'],['-1.005',2,true,'-1.01'],
 ['9999999999999999999999999999999999999999.995',2,true,'10,000,000,000,000,000,000,000,000,000,000,000,000,000.00'],
 ['9007199254740993.005',2,true,'9,007,199,254,740,993.01'],
 ['0.0099',2,true,'<0.01'],['-0.0099',2,true,'-<0.01'],['0.0001',3,false,'<0.001'],['-0.0001',3,false,'-<0.001'],
 ['0.001',3,false,'0.001'],['0.010',2,true,'0.01'],['-0.0000',2,true,'0.00'],['-0.0000',3,false,'0'],
 ['0012.340000',3,false,'12.34'],['2.9995',3,false,'3'],['1.2345',3,false,'1.235'],['-1.2345',3,false,'-1.235'],
 ['1e-7',3,false,'<0.001'],[1e-7,3,false,'<0.001'],['1.25e3',2,true,'1,250.00'],['1.23e-2',3,false,'0.012'],
 ['0',2,true,'0.00'],[0,3,false,'0'],['-0',3,false,'0'],['0e-20',2,true,'0.00'],
 [undefined,2,true,'—'],[null,2,true,'—'],['',2,true,'—'],[false,2,true,'—'],['NaN',2,true,'—'],
 ['Infinity',2,true,'—'],[Infinity,2,true,'—'],[' 2.0',2,true,'—'],['12.34x',2,true,'—'],['1,234.00',2,true,'—'],
 ['1e999',2,true,'—'],['123',9,true,'—'],['%',3,false,'—'],['12% ',3,false,'—']
];
for(const language of ['zh-CN','en-US']){
 const node={setAttribute(){}};const context={window:{BPWorkspace:{get:()=>({language})}},document:{documentElement:{},querySelector:()=>node}};
 vm.runInNewContext(source,context);
 for(const [value,places,fixed,expected] of cases)assert.equal(context.window.BPDisplay.assetDecimal(value,places,fixed),expected,JSON.stringify([language,value,places,fixed]));
}
console.log('PASS 76 exact decimal cases in zh-CN/en-US');
