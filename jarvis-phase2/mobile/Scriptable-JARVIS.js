// JARVIS CEO Ultimate V3 — one script, 13 widget modes.
const BASE="https://jarvis.lcarlie.shop", KEY="jarvis.widget.token.v1";
const modes={
ceo:["CEO ULTIMATE","#52DFCE",[["Web ziyaretçi","web_visitors"],["Trendyol ziyaretçi","trendyol_visitors"],["Instagram takipçi","instagram_followers"],["Instagram görüntülenme","instagram_views"],["Okunmamış mail","mail_unread"],["Yanıtlamamız gereken","mail_needs_reply"],["Yanıt beklediklerimiz","mail_awaiting_reply"],["Hazırlanacak sipariş","orders_preparing"],["Aktif ajanlar","active_agents"],["Bekleyen onay","pending_approvals"]]],
growth:["GROWTH RADAR","#52DFCE",[["Web ziyaretçi","web_visitors"],["Anlık web ziyaretçi","web_live_visitors"],["Trendyol ziyaretçi","trendyol_visitors"],["Ürün görüntüleme","product_views"],["Favoriler","favorites"],["Sepetler","carts"],["Organik tıklama","organic_clicks"]]],
market:["MARKETPLACE OS","#FF9955",[["Trendyol","trendyol_visitors"],["Hepsiburada","hepsiburada_visitors"],["idefix","idefix_visitors"],["n11","n11_visitors"],["Farmazon","farmazon_visitors"],["Kampanya fırsatları","campaign_opportunities"],["Bekleyen sorular","marketplace_questions"]]],
social:["SOCIAL INTELLIGENCE","#D68DDC",[["Takipçi","instagram_followers"],["Görüntülenme","instagram_views"],["Erişim","instagram_reach"],["Yeni takipçi","instagram_new_followers"],["Profil ziyaretleri","instagram_profile_visits"],["Reels izlenme","reels_views"],["Story izlenme","story_views"],["Beğeni","instagram_likes"],["Kaydetme","instagram_saves"],["Paylaşım","instagram_shares"],["Link tıklama","instagram_link_clicks"]]],
mail:["MAIL INTELLIGENCE","#6BB8FF",[["Gelen kutusu","mail_inbox"],["Okunmamış","mail_unread"],["Biz yanıtlayacağız","mail_needs_reply"],["Karşı taraf yanıtlayacak","mail_awaiting_reply"],["Müşteri dönüşleri","new_customer_replies"],["Çıkış talepleri","mail_unsubscribe"],["Spam inceleme","mail_spam_review"]]],
orders:["ORDER CENTER","#52DFCE",[["Yeni sipariş","new_orders"],["Hazırlanacak","orders_preparing"],["Kargo","shipping"],["İade","returns"],["Gecikme","orders_delayed"],["Web sipariş","web_orders"],["Trendyol sipariş","trendyol_orders"],["HB sipariş","hepsiburada_orders"],["idefix sipariş","idefix_orders"],["n11 sipariş","n11_orders"],["Farmazon sipariş","farmazon_orders"]]],
ads:["ADS INTELLIGENCE","#A5A3FF",[["Reklam erişimi","ad_reach"],["Meta gösterim","meta_impressions"],["Meta tıklama","meta_clicks"],["Google gösterim","google_impressions"],["Google tıklama","google_clicks"]]],
communication:["COMMUNICATION","#65D994",[["WhatsApp yanıt","whatsapp_needs_reply"],["Instagram DM","instagram_dm_pending"],["Instagram yorum","instagram_comments_pending"],["Pazaryeri soruları","marketplace_questions"],["Mail yanıt","mail_needs_reply"]]],
global:["GLOBAL EXPANSION","#52DFCE",[["İhracat fırsatları","export_opportunities"],["Distribütör dönüşü","distributor_replies"]]],
creative:["CREATIVE STUDIO","#E9A6CF",[["İçerik görüntülenme","creative_views"],["İnceleme bekleyen","creative_pending"]]],
red:["RED TEAM","#FF8E86",[["Güvenlik uyarıları","security_alerts"],["Kalite uyarıları","quality_alerts"]]],
office:["AI OFFICE","#52DFCE",[["Aktif ajanlar","active_agents"],["Devam eden görev","tasks_running"],["Tamamlanan görev","tasks_completed"]]],
decisions:["CEO DECISIONS","#EAC479",[["Bekleyen onay","pending_approvals"],["Stok uyarısı","stock_alerts"],["Geciken sipariş","orders_delayed"]]]
};
let mode=String(args.widgetParameter||"ceo").trim().toLowerCase();
if(!modes[mode])mode="ceo";
if(!config.runsInWidget){
 const a=new Alert();a.title="JARVIS V3";a.message="Salt okunur widget anahtarı";
 a.addSecureTextField("API anahtarı");a.addAction("Kaydet");a.addAction("Önizle");a.addDestructiveAction("Anahtarı sil");a.addCancelAction("Vazgeç");
 const c=await a.presentAlert();
 if(c===0&&a.textFieldValue(0).trim().length>=32)Keychain.set(KEY,a.textFieldValue(0).trim());
 if(c===2&&Keychain.contains(KEY))Keychain.remove(KEY);
 if(c===-1){Script.complete();return;}
 const picker=new Alert();picker.title="Widget seç";const keys=Object.keys(modes);keys.forEach(k=>picker.addAction(modes[k][0]));picker.addCancelAction("CEO");const pick=await picker.presentSheet();mode=keys[pick]||"ceo";
}
let data=null,status="Anahtar bekleniyor";
if(Keychain.contains(KEY)){
 try{
 const req=new Request(BASE+"/api/mobile/widget");req.headers={Authorization:"Bearer "+Keychain.get(KEY),Accept:"application/json"};req.onRedirect=()=>null;req.timeoutInterval=12;
 const p=await req.loadJSON();if(req.response.statusCode!==200||p.version!==1||!p.metrics)throw Error("API");
 data=p;status="Sorgu "+new Date().toLocaleTimeString("tr-TR",{hour:"2-digit",minute:"2-digit"});
 }catch(_){status="API erişilemiyor";}
}
const [name,accent,rows]=modes[mode], w=new ListWidget(), color=new Color(accent), muted=new Color("#A1B5C5");
const g=new LinearGradient();g.colors=[new Color("#080F18"),new Color("#192D3A")];g.locations=[0,1];w.backgroundGradient=g;w.setPadding(13,13,13,13);w.url=BASE;w.refreshAfterDate=new Date(Date.now()+900000);
function t(p,s,z,c,b=false){const x=p.addText(String(s));x.font=b?Font.boldSystemFont(z):Font.mediumSystemFont(z);x.textColor=c;x.minimumScaleFactor=.65;x.lineLimit=1;return x;}
function value(k){const m=data?.metrics?.[k];return m?.status==="ok"&&Number.isSafeInteger(m.value)&&m.value>=0?m.value.toLocaleString("tr-TR"):m?.status==="stale"?"Eski":"—";}
function card(parent,item){const b=parent.addStack();b.layoutVertically();b.setPadding(6,8,6,8);b.cornerRadius=9;b.backgroundColor=new Color("#213543");b.size=new Size(0,43);t(b,item[0],10,muted);t(b,value(item[1]),19,Color.white(),true);}
const family=config.widgetFamily||"large";
t(w,"J.A.R.V.I.S.",family==="small"?18:22,color,true);t(w,name,10,muted,true);w.addSpacer(6);
const limit=family==="small"?2:family==="medium"?4:rows.length;
const visible=rows.slice(0,limit);
for(let i=0;i<visible.length;i+=2){const r=w.addStack();card(r,visible[i]);if(visible[i+1]){r.addSpacer(5);card(r,visible[i+1]);}w.addSpacer(4);}
w.addSpacer();t(w,status,9,muted);Script.setWidget(w);if(!config.runsInWidget)await w.presentLarge();Script.complete();
