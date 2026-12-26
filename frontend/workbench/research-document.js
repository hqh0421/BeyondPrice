'use strict';
window.BPResearchDocument=(()=>{
  const encoder=new TextEncoder();
  const mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document';
  const namespace='http://schemas.openxmlformats.org/wordprocessingml/2006/main';
  const escape=(text)=>String(text).replace(/[\x00-\x08\x0B\x0C\x0E-\x1F\uFFFE\uFFFF]/g,'')
    .replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'})[ch]);
  const contentTypes='<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'+
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'+
    '<Default Extension="xml" ContentType="application/xml"/>'+
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'+
    '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>';
  const rels=(path,type)=>'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'+type+'" Target="'+path+'"/></Relationships>';
  function style(id,label,size,{bold=false,level,defaultStyle=false}={}){
    return '<w:style w:type="paragraph" w:styleId="'+id+'"'+(defaultStyle?' w:default="1"':'')+'><w:name w:val="'+label+'"/>'+
      '<w:pPr>'+((level!==undefined||id==='Title')?'<w:keepNext/><w:keepLines/>':'')+
      '<w:spacing w:before="'+(level!==undefined?160:0)+'" w:after="100" w:line="264" w:lineRule="auto"/>'+
      (level!==undefined?'<w:outlineLvl w:val="'+level+'"/>':'')+'</w:pPr>'+
      '<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="微软雅黑"/>'+
      (bold?'<w:b/><w:bCs/>':'')+'<w:sz w:val="'+size+'"/><w:szCs w:val="'+size+'"/></w:rPr></w:style>';
  }
  function paragraph(content,role='Normal',right=false){
    const text=String(content??'');
    if(!text.trim())return '';
    const contentXml=text.split('\n').map(part=>'<w:r><w:t xml:space="preserve">'+escape(part)+'</w:t></w:r>').join('<w:r><w:br/></w:r>');
    return '<w:p><w:pPr><w:pStyle w:val="'+role+'"/>'+(right?'<w:jc w:val="right"/>':'')+'</w:pPr>'+contentXml+'</w:p>';
  }
  function table(data){
    const count=Math.max(1,...data.map(row=>row.length));
    const width=Math.floor(9638/count);
    const headers=data.map((row,i)=>'<w:tr><w:trPr><w:cantSplit/>'+(i===0?'<w:tblHeader/>':'')+'</w:trPr>'+
      Array.from({length:count},(_,col)=>{
        const value=row[col]??'';
        const align=i>0&&col>0&&/^[-+−]?[0-9,. ]+(?:%|×| 倍)?$/.test(value);
        return '<w:tc><w:tcPr><w:tcW w:w="'+width+'" w:type="dxa"/>'+
          (i===0?'<w:shd w:fill="E8EEF2"/>':'')+'</w:tcPr>'+(paragraph(value,i===0?'TableHeader':'TableText',align)||'<w:p/>')+'</w:tc>';
      }).join('')+'</w:tr>').join('');
    const borders=['top','left','bottom','right','insideH','insideV'].map(side=>'<w:'+side+' w:val="single" w:sz="4" w:color="D9E1E5"/>').join('');
    return '<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblLayout w:type="fixed"/>'+
      '<w:tblBorders>'+borders+'</w:tblBorders></w:tblPr><w:tblGrid>'+('<w:gridCol w:w="'+width+'"/>').repeat(count)+'</w:tblGrid>'+headers+'</w:tbl>';
  }
  const crcTable=Array.from({length:256},(_,i)=>{
    for(let j=0;j<8;j++)i=(i>>>1)^((i&1)?0xedb88320:0);
    return i>>>0;
  });
  function crc32(data){
    let crc=0xffffffff;
    for(const byte of data)crc=(crc>>>8)^crcTable[(crc^byte)&255];
    return (crc^0xffffffff)>>>0;
  }
  function zip(parts){
    const local=[],directory=[];
    let offset=0,centralSize=0;
    for(const [filename,xml] of parts){
      const name=encoder.encode(filename),data=encoder.encode(xml),crc=crc32(data);
      const header=new ArrayBuffer(30),h=new DataView(header);
      h.setUint32(0,0x04034b50,true);h.setUint16(4,20,true);h.setUint16(12,33,true);
      h.setUint32(14,crc,true);h.setUint32(18,data.length,true);h.setUint32(22,data.length,true);
      h.setUint16(26,name.length,true);local.push(header,name,data);
      const item=new ArrayBuffer(46),d=new DataView(item);
      d.setUint32(0,0x02014b50,true);d.setUint16(4,20,true);d.setUint16(6,20,true);d.setUint16(14,33,true);
      d.setUint32(16,crc,true);d.setUint32(20,data.length,true);d.setUint32(24,data.length,true);
      d.setUint16(28,name.length,true);d.setUint32(42,offset,true);
      directory.push(item,name);centralSize+=item.byteLength+name.length;
      offset+=header.byteLength+name.length+data.length;
    }
    const final=new ArrayBuffer(22),footer=new DataView(final);
    footer.setUint32(0,0x06054b50,true);footer.setUint16(8,parts.length,true);footer.setUint16(10,parts.length,true);
    footer.setUint32(12,centralSize,true);footer.setUint32(16,offset,true);
    return new Blob([...local,...directory,final],{type:mime});
  }
  function make(blocks){
    const body=blocks.map(block=>block.type==='table'?table(block.rows):paragraph(block.text,block.type)).join('');
    const document='<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="'+namespace+'"><w:body>'+body+
      '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="960" w:right="1134" w:bottom="960" w:left="1134" w:header="480" w:footer="480" w:gutter="0"/></w:sectPr></w:body></w:document>';
    const styles='<w:styles xmlns:w="'+namespace+'">'+style('Normal','Normal',22,{defaultStyle:true})+
      style('Title','Title',36,{bold:true})+style('Heading1','heading 1',28,{bold:true,level:0})+
      style('Heading2','heading 2',24,{bold:true,level:1})+style('TableHeader','Table Header',18,{bold:true})+
      style('TableText','Table Text',18)+'</w:styles>';
    return zip([['[Content_Types].xml',contentTypes],['_rels/.rels',rels('word/document.xml','officeDocument')],
      ['word/document.xml',document],['word/styles.xml',styles],['word/_rels/document.xml.rels',rels('styles.xml','styles')]]);
  }
  return Object.freeze({make});
})();
