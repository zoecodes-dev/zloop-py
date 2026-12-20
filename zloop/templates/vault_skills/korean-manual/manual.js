// 매뉴얼 공용 동작: 명령 블록 복사 버튼(button.lc). 1~3번 매뉴얼에서 옮김.
(function(){
  function textOf(h){ var d=document.createElement('div'); d.innerHTML=h; return d.textContent; }
  function stripComment(t){
    var q1=0,q2=0;
    for(var i=0;i<t.length;i++){
      var ch=t[i];
      if(ch==="'"&&q2%2===0) q1++;
      else if(ch==='"'&&q1%2===0) q2++;
      else if(ch==='#'&&q1%2===0&&q2%2===0&&i>0&&/\s/.test(t[i-1])) return t.slice(0,i);
    }
    return t;
  }
  function esc(t){
    return t.replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  }
  function copyText(t, btn){
    var ok=function(){
      btn.textContent='복사됨'; btn.classList.add('done');
      setTimeout(function(){ btn.textContent='복사'; btn.classList.remove('done'); },1400);
    };
    var fb=function(){
      var ta=document.createElement('textarea');
      ta.value=t; ta.style.position='fixed'; ta.style.top='-1000px';
      document.body.appendChild(ta); ta.select();
      try{ document.execCommand('copy'); ok(); }catch(e){}
      document.body.removeChild(ta);
    };
    if(navigator.clipboard&&navigator.clipboard.writeText){
      navigator.clipboard.writeText(t).then(ok,fb);
    } else { fb(); }
  }

  var PROMPT=/^\s*[$>]\s/;
  var pres = document.querySelectorAll('.cmdbox pre, .cmd > pre');
  Array.prototype.forEach.call(pres, function(pre){
    var host = pre.querySelector('code') || pre;
    var lines = host.innerHTML.split('\n');
    var plains = lines.map(textOf);
    var hasPrompt = plains.some(function(p){ return PROMPT.test(p); });

    var groups=[], cur=null;
    plains.forEach(function(p, i){
      var trimmed=p.trim();
      var isCmd = hasPrompt ? PROMPT.test(p)
                            : (trimmed.length>0 && trimmed.charAt(0)!=='#');
      if(cur){ cur.push(i); if(!/\\\s*$/.test(p)){ groups.push(cur); cur=null; } return; }
      if(isCmd){ cur=[i]; if(!/\\\s*$/.test(p)){ groups.push(cur); cur=null; } }
    });
    if(cur) groups.push(cur);
    if(!groups.length) return;

    var map={};
    groups.forEach(function(g){
      var t=g.map(function(i){
        return plains[i].replace(/^\s*[$>]\s?/,'').replace(/\\\s*$/,'').trim();
      }).join(' ');
      t=stripComment(t).trim();
      if(t) map[g[0]]=t;
    });

    host.innerHTML = lines.map(function(h,i){
      return map[i]===undefined ? h
        : h + '<button type="button" class="lc" data-c="'+esc(map[i])+'">복사</button>';
    }).join('\n');
  });

  Array.prototype.forEach.call(document.querySelectorAll('button.lc'), function(b){
    b.addEventListener('click', function(){ copyText(b.getAttribute('data-c'), b); });
  });
})();
