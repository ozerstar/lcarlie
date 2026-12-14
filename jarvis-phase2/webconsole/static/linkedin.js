// 10.12.2026: LinkedIn bağlantısı (istemci sırrı sahibin elinden sunucuya; sohbete girmez).
// İki uygulama: şahsi profil (Share + OpenID) ve şirket sayfası (Community Management API tek başına).
let csrf = '';
const VARSAYILAN_ID = { SAHSI: '77i7hul7e03sja', SIRKET: '77clxs2u7uh7ly' };

function alan(kart, ad) { return kart.querySelector(`[data-alan="${ad}"]`); }

function hesapMetni(h) {
  if (!h || !h.bagli) return h && h.sir_var ? '· anahtar kayıtlı, bağlı değil' : '· bağlı değil';
  return '· bağlı' + (h.bitis ? `, izin ${new Date(h.bitis).toLocaleDateString('tr-TR')} tarihine kadar` : '');
}

async function yenile() {
  const oturum = await fetch('/api/session', { credentials: 'same-origin' }).then((r) => r.json());
  if (!oturum.authenticated) { location.href = '/?donus=linkedin'; return; }
  csrf = oturum.csrf_token;
  const r = await fetch('/api/linkedin/durum', { credentials: 'same-origin' });
  const d = r.ok ? await r.json() : {};
  document.querySelectorAll('[data-hesap]').forEach((kart) => {
    const hesap = kart.dataset.hesap;
    const h = d[hesap.toLowerCase()];
    alan(kart, 'durum').textContent = r.ok ? hesapMetni(h) : '· durum okunamadı';
    if (!alan(kart, 'id').value) alan(kart, 'id').value = (h && h.istemci_id) || VARSAYILAN_ID[hesap];
  });
}

document.querySelectorAll('[data-hesap] form').forEach((form) => {
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const kart = form.closest('[data-hesap]');
    const r = await fetch('/api/linkedin/istemci', {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify({ hesap: kart.dataset.hesap, client_id: alan(kart, 'id').value,
        client_secret: alan(kart, 'sir').value }),
    });
    const d = await r.json().catch(() => ({}));
    alan(kart, 'sir').value = '';
    alan(kart, 'not').textContent = r.ok ? 'Kaydedildi. Şimdi “Bağlan”a bas.' : (d.error || 'Kaydedilemedi');
    if (r.ok) yenile();
  });
});

const sonuc = new URLSearchParams(location.search);
if (sonuc.has('sonuc')) {
  const kutu = document.getElementById('liSonuc');
  kutu.hidden = false;
  kutu.textContent = sonuc.get('sonuc') === 'ok'
    ? 'LinkedIn bağlandı. Onaylı postlar sıradaki yayın saatinde gider.'
    : 'Bağlanamadı: ' + (sonuc.get('neden') || 'bilinmeyen hata');
  history.replaceState(null, '', '/linkedin.html');
}
yenile();
