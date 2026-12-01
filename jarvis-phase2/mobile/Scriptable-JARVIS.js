// JARVIS Growth OS — Scriptable. Run in app to configure the widget token.
const BASE = "https://jarvis.lcarlie.shop";
const KEY = "jarvis.widget.token.v1";
if (!config.runsInWidget) {
  const a = new Alert();
  a.title = "JARVIS";
  a.message = "Sunucuda oluşturulan salt okunur widget anahtarı.";
  a.addSecureTextField("Widget anahtarı");
  a.addAction("Kaydet");
  a.addAction("Önizle");
  a.addDestructiveAction("Anahtarı sil");
  a.addCancelAction("Vazgeç");
  const choice = await a.presentAlert();
  if (choice === 0 && a.textFieldValue(0).trim().length >= 32) Keychain.set(KEY,a.textFieldValue(0).trim());
  if (choice === 2 && Keychain.contains(KEY)) Keychain.remove(KEY);
}
let data = null, status = "Bağlantı bekleniyor";
if (Keychain.contains(KEY)) {
  try {
    const r = new Request(BASE + "/api/mobile/widget");
    r.headers = {Authorization:"Bearer "+Keychain.get(KEY),Accept:"application/json"};
    r.onRedirect = () => null;
    r.timeoutInterval = 12;
    const payload = await r.loadJSON();
    if (r.response.statusCode !== 200 || payload.version !== 1 || !payload.metrics) throw new Error("API");
    data = payload; status = "Son sorgu: " + new Date().toLocaleTimeString("tr-TR",{hour:"2-digit",minute:"2-digit"});
  } catch (_) {status = "API erişilemiyor • veriler gösterilmiyor";}
}
const w = new ListWidget();
w.setPadding(15,15,15,15);
w.backgroundColor = new Color("#0D141E");
w.url = BASE;
w.refreshAfterDate = new Date(Date.now()+15*60000);
const teal = new Color("#52DFCE"), muted = new Color("#9AAFC1"), white = Color.white();
function t(p,s,z,c,b=false){const x=p.addText(s);x.font=b?Font.boldSystemFont(z):Font.mediumSystemFont(z);x.textColor=c;x.minimumScaleFactor=.65;return x;}
function val(k){const m=data?.metrics?.[k];return m?.status==="ok" && Number.isSafeInteger(m.value) && m.value>=0 ? m.value.toLocaleString("tr-TR") : "—";}
function row(label,key){const r=w.addStack();r.centerAlignContent();t(r,label,12,muted);r.addSpacer();t(r,val(key),15,white,true);w.addSpacer(3);}
function heading(s){w.addSpacer(7);t(w,s,10,teal,true);w.addSpacer(3);}
t(w,"J.A.R.V.I.S.",23,teal,true);
t(w,"L’CARLIÉ GROWTH OS",10,muted,true);
w.addSpacer(8);
const top=w.addStack();
for(const [label,key,col] of [["WEB SİTESİ","web_visitors","#52DFCE"],["TRENDYOL","trendyol_visitors","#FF934F"]]){
 const c=top.addStack();c.layoutVertically();c.backgroundColor=new Color("#1B2B39");c.cornerRadius=10;c.setPadding(7,10,7,10);c.size=new Size(0,53);
 t(c,label,10,new Color(col),true);t(c,val(key),23,white,true);top.addSpacer(7);
}
heading("DİJİTAL BÜYÜME");
row("Ürün görüntüleme","product_views");row("Favoriler","favorites");row("Sepetler","carts");row("Instagram erişimi","instagram_reach");row("Reklam erişimi","ad_reach");
heading("SİPARİŞ KONTROLÜ");
row("Yeni sipariş","new_orders");row("Kargo","shipping");row("İade","returns");
heading("AI COMPANY OS");
row("Aktif ajanlar","active_agents");row("Bekleyen onaylar","pending_approvals");
w.addSpacer();t(w,status,9,muted);
Script.setWidget(w);
if(!config.runsInWidget) await w.presentLarge();
Script.complete();
