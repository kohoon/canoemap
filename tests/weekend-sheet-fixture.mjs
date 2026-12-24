export function sheetFixture(){
 const headers=['닉네임','사는 지역','선호 카누잉 스타일','보유 보트 종류','수상레저 경력(카누 포함)','안내받고 싶은 지역 범위','최초 입력 시각','최종 수정 시각','입력 구분','가명 회원번호','이벤트 ID'];
 class Sheet {
  constructor(){this.rows=[[...headers]];this.failAppend=false;}
  getLastRow(){return this.rows.length;}
  appendRow(row){if(this.failAppend){this.failAppend=false;throw Error('fixture write failure');}this.rows.push([...row]);}
  getRange(r,c,n,m){return {getValues:()=>Array.from({length:n},(_,i)=>Array.from({length:m},(_,j)=>this.rows[r+i-1]?.[c+j-1]??'')),setValues:values=>{for(let i=0;i<n;i++){this.rows[r+i-1]??=[];for(let j=0;j<m;j++)this.rows[r+i-1][c+j-1]=values[i][j];}}};}
 }
 const latest=new Sheet(),history=new Sheet();
 return {latest,history,app:{getActiveSpreadsheet:()=>({getId:()=> '1HtVAoZ0Yhs-3F3ePQofpVgIi7B34c5yKr5uHUOahMcY',getSheetByName:name=>name==='카누잉 위켄드'?latest:name==='카누잉 위켄드 이력'?history:null})}};
}
