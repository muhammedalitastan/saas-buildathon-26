import { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowDownToLine,
  ArrowRight,
  ArrowUpRight,
  BadgeCheck,
  BarChart3,
  Check,
  ChevronDown,
  CircleHelp,
  Clipboard,
  Clock3,
  Copy,
  Download,
  ExternalLink,
  FileClock,
  Heart,
  Image as ImageIcon,
  LoaderCircle,
  Menu,
  MessageSquareText,
  PackageCheck,
  Play,
  Radar,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Tag,
  TrendingUp,
  TriangleAlert,
  Video,
  Wallet,
  X,
} from "lucide-react";

const API_BASE = (
  import.meta.env.VITE_API_BASE_URL ||
  (import.meta.env.DEV ? "" : "http://127.0.0.1:8000")
).replace(/\/$/, "");
const HISTORY_KEY = "sinyalden-satisa.analysis-history.v1";
const STANLEY_URL = "https://www.stanley1913.com/products/classic-legendary-bottle-1-0-qt";
let pdfMakeInstance;

const PRODUCT_PRESETS = [
  { label: "Stanley Classic Termos 1.0 L", url: STANLEY_URL },
  { label: "Apple AirPods Pro", url: "https://www.apple.com/airpods-pro/" },
  { label: "Philips Airfryer", url: "https://www.philips.com.tr/c-m-ho/yemek-hazirlama/airfryer" },
  { label: "Logitech MX Master 3S", url: "https://www.logitech.com/en-us/products/mice/mx-master-3s.910-006556.html" },
  { label: "JBL Flip 6", url: "https://www.jbl.com/bluetooth-speakers/FLIP-6-.html" },
];

const DEMO_ANALYSIS = {
  product_title: "Stanley Classic Termos 1.0 L",
  original_image_url: "demo:original",
  roi_savings_try: 12500,
  commercial_recommendation:
    "Ürünü orta-üst fiyat bandında konumlandırın. Kapasite ve uzun süreli sıcak/soğuk tutma beklentisini ürün sayfasının ilk ekranında netleştirin; kargo ve kapak uyumluluğu sorularına satın alma öncesinde cevap verin.",
  market_card: {
    min_price: 1849,
    avg_price: 2249,
    max_price: 2599,
    current_price: 2199,
    position_label: "Örnek pazar ortalamasının %2 altında",
    competitors: [
      { name: "Örnek mağaza A", price: 1849, currency: "TRY", stock_status: "Stokta", url: "https://www.google.com/search?q=Stanley+Classic+1L+termos" },
      { name: "Örnek mağaza B", price: 2249, currency: "TRY", stock_status: "Stokta", url: "https://www.google.com/search?q=Stanley+Classic+1L+termos" },
      { name: "Örnek mağaza C", price: 2599, currency: "TRY", stock_status: "Sınırlı stok", url: "https://www.google.com/search?q=Stanley+Classic+1L+termos" },
    ],
  },
  customer_voice: {
    praised: [
      { text: "İçeceği uzun süre sıcak tutması", source_urls: [] },
      { text: "Sağlam gövde ve günlük kullanıma uygunluk", source_urls: [] },
      { text: "Büyük kapasite ve kolay taşınabilirlik", source_urls: [] },
    ],
    complaints: [
      { text: "Ağırlığının doluyken artması", preventive_action: "Ürün görsellerinde dolu ağırlık ve ölçü bilgisini görünür verin.", source_urls: [] },
      { text: "Kapak temizliğinin zaman alması", preventive_action: "Kapak parçalarının temizliğini gösteren kısa bakım rehberi ekleyin.", source_urls: [] },
      { text: "Taşıma sırasında sızdırma endişesi", preventive_action: "Kapağın doğru kapatılmasını anlatan bir kullanım görseli ekleyin.", source_urls: [] },
    ],
    faqs: [
      { question: "Termos ne kadar süre sıcak tutar?", answer: "Sıcak tutma süresi ortam sıcaklığına, dolum miktarına ve kapağın açılma sıklığına göre değişir; üretici verisini ürün sayfasında belirtin.", source_urls: [] },
      { question: "Bulaşık makinesinde yıkanabilir mi?", answer: "Temizlik yöntemini ürünün üretici bakım talimatına göre uygulayın; kapak parçalarını ayrıca kontrol edin.", source_urls: [] },
      { question: "Çantada taşırken sızdırır mı?", answer: "Kapağın tamamen kapalı ve doğru takılı olduğundan emin olun; kullanım talimatındaki taşıma önerilerini izleyin.", source_urls: [] },
    ],
  },
  listing_copy: {
    seo_title: "Stanley Classic Termos 1 L | Dayanıklı Tasarım",
    short_description:
      "Günlük yolculuklardan açık hava molalarına kadar içeceğinizi yanınızda taşıyın. 1 litrelik kapasite, dayanıklı gövde ve kullanımı kolay kapak tasarımıyla rutininize eşlik eder. Ölçü ve bakım ayrıntıları için ürün özelliklerini inceleyin.",
    top_faq_question: "Stanley Classic Termos 1 L nasıl temizlenir?",
    top_faq_answer:
      "En iyi sonuç için ürünle birlikte gelen üretici bakım talimatlarını izleyin. Kapak parçalarını ayırıp durulayın ve yeniden kullanmadan önce tamamen kurutun.",
    ad_hook: "Günün planı değişse de içeceğin yanında. Stanley Classic 1 L ile rotana hazır ol.",
  },
  media: {
    lifestyle_image_url: "demo:lifestyle",
    video_url: null,
    video_job_id: null,
    video_status: "demo",
  },
  sources: [
    { label: "Ürün araştırması", url: STANLEY_URL, kind: "demo" },
    { label: "Pazar örneği", url: "https://www.google.com/search?q=Stanley+Classic+1L+termos", kind: "demo" },
  ],
};

const GROWTH_TABS = [
  { id: "praised", label: "Övülenler", icon: Heart },
  { id: "complaints", label: "Şikâyetler", icon: TriangleAlert },
  { id: "faqs", label: "Sık sorulanlar", icon: CircleHelp },
];

const LISTING_TABS = [
  { id: "seo_title", label: "SEO başlığı" },
  { id: "short_description", label: "Açıklama" },
  { id: "faq", label: "SSS cevabı" },
  { id: "ad_hook", label: "Reklam kancası" },
];

function artworkSvg(kind = "original") {
  const scene = kind === "lifestyle";
  const background = scene
    ? `<rect width="1000" height="620" fill="url(#sky)"/><circle cx="780" cy="142" r="72" fill="#F9D995" opacity=".8"/><path d="M0 400 180 260l150 146 160-202 244 222 160-179 106 108v265H0z" fill="#557568"/><path d="m0 468 218-142 156 112 177-120 216 135 137-108 96 81v194H0z" fill="#334F46"/><path d="M0 500q250-40 500 0t500 0v120H0z" fill="#D6C7A2"/>`
    : `<rect width="1000" height="620" fill="url(#studio)"/><circle cx="790" cy="160" r="160" fill="#C5D8CD" opacity=".22"/><path d="M0 460q220-120 500 0t500 0v160H0z" fill="#D8DED8"/>`;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 620">
    <defs>
      <linearGradient id="studio" x2="0" y2="1"><stop stop-color="#EDF2EC"/><stop offset="1" stop-color="#D6E1D8"/></linearGradient>
      <linearGradient id="sky" x2="0" y2="1"><stop stop-color="#BDD9CC"/><stop offset="1" stop-color="#E8DFC2"/></linearGradient>
      <linearGradient id="steel" x2="1" y2=".2"><stop stop-color="#102B24"/><stop offset=".23" stop-color="#537267"/><stop offset=".44" stop-color="#213F34"/><stop offset=".72" stop-color="#6A8176"/><stop offset="1" stop-color="#18372C"/></linearGradient>
      <filter id="shadow" x="-60%" y="-30%" width="220%" height="220%"><feGaussianBlur stdDeviation="22"/></filter>
    </defs>
    ${background}
    <ellipse cx="500" cy="514" rx="178" ry="28" fill="#0F172A" opacity=".25" filter="url(#shadow)"/>
    <g transform="translate(353 76)">
      <rect x="116" y="12" width="166" height="61" rx="19" fill="#18372C"/>
      <rect x="133" y="0" width="130" height="25" rx="11" fill="#B5C5BA"/>
      <path d="M105 67h188l32 60-10 283q-4 49-53 53H137q-49-4-53-53l-10-283z" fill="url(#steel)" stroke="#D8E2D9" stroke-width="5"/>
      <path d="M76 134h252" stroke="#B6C5BA" stroke-width="6" opacity=".72"/>
      <path d="M105 378h188" stroke="#B6C5BA" stroke-width="4" opacity=".5"/>
      <path d="M124 147v205" stroke="#E4ECE4" stroke-width="9" opacity=".16" stroke-linecap="round"/>
      <text x="199" y="261" text-anchor="middle" fill="#E6EDE5" font-family="Arial,sans-serif" font-weight="700" font-size="27" letter-spacing="3">STANLEY</text>
      <text x="199" y="292" text-anchor="middle" fill="#D4DED5" font-family="Arial,sans-serif" font-size="12" letter-spacing="4">CLASSIC</text>
      <path d="M286 139q59 8 53 73l-4 103q-4 41-47 44" fill="none" stroke="#D2DDD4" stroke-width="13" opacity=".8"/>
    </g>
    <g opacity=".75" fill="#FBFCF8"><circle cx="130" cy="145" r="5"/><circle cx="846" cy="340" r="4"/><circle cx="746" cy="455" r="6"/></g>
  </svg>`;
}

const DEMO_ORIGINAL = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(artworkSvg("original"))}`;
const DEMO_LIFESTYLE = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(artworkSvg("lifestyle"))}`;

async function loadPdfImage(url) {
  const parsedUrl = new URL(url);
  if (
    parsedUrl.protocol !== "https:" ||
    (parsedUrl.hostname !== "fal.media" && !parsedUrl.hostname.endsWith(".fal.media"))
  ) {
    throw new Error("fal.ai kullanım görseli güvenli bir HTTPS adresi değil.");
  }
  const response = await fetch(parsedUrl.href, { mode: "cors" });
  if (!response.ok) throw new Error(`Kullanım görseli alınamadı (HTTP ${response.status}).`);
  const objectUrl = URL.createObjectURL(await response.blob());
  try {
    const image = new Image();
    image.src = objectUrl;
    await image.decode();
    const scale = Math.min(1, 1200 / image.naturalWidth, 1200 / image.naturalHeight);
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Kullanım görseli PDF için işlenemedi.");
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.9);
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

async function getPdfMake() {
  if (pdfMakeInstance) return pdfMakeInstance;
  const [pdfModule, fontsModule] = await Promise.all([
    import("pdfmake/build/pdfmake.js"),
    import("pdfmake/build/vfs_fonts.js"),
  ]);
  const pdfMake = pdfModule.default;
  pdfMake.addVirtualFileSystem(fontsModule.default);
  pdfMakeInstance = pdfMake;
  return pdfMakeInstance;
}

function readHistory() {
  try {
    const stored = JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]");
    return Array.isArray(stored) ? stored : [];
  } catch (error) {
    console.warn("Analiz geçmişi okunamadı:", error);
    return [];
  }
}

function formatTry(value, fractionDigits = 0) {
  if (value == null || !Number.isFinite(Number(value))) return "—";
  return new Intl.NumberFormat("tr-TR", {
    style: "currency",
    currency: "TRY",
    maximumFractionDigits: fractionDigits,
    minimumFractionDigits: 0,
  }).format(Number(value));
}

function imageFor(analysis, mode, variant = "lifestyle") {
  if (mode === "demo") return variant === "original" ? DEMO_ORIGINAL : DEMO_LIFESTYLE;
  return variant === "original" ? analysis.original_image_url : analysis.media?.lifestyle_image_url;
}

function saveBlob(blob, filename) {
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1500);
}

async function downloadMedia(url, filename, mode, variant) {
  if (mode === "demo") {
    saveBlob(new Blob([artworkSvg(variant)], { type: "image/svg+xml" }), filename.replace(/\.[^.]+$/, ".svg"));
    return;
  }
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Dosya indirilemedi (HTTP ${response.status}).`);
  saveBlob(await response.blob(), filename);
}

function App() {
  const [analysis, setAnalysis] = useState(DEMO_ANALYSIS);
  const [isDemo, setIsDemo] = useState(true);
  const [isCached, setIsCached] = useState(false);
  const [productName, setProductName] = useState(DEMO_ANALYSIS.product_title);
  const [url, setUrl] = useState(STANLEY_URL);
  const [apiHealth, setApiHealth] = useState("checking");
  const [connectionResults, setConnectionResults] = useState(null);
  const [testing, setTesting] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [notice, setNotice] = useState(null);
  const [history, setHistory] = useState(readHistory);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [productsOpen, setProductsOpen] = useState(false);
  const [connectionsOpen, setConnectionsOpen] = useState(false);
  const [currentPage, setCurrentPage] = useState("dashboard");
  const [exportingPdf, setExportingPdf] = useState(false);
  const [voiceTab, setVoiceTab] = useState("praised");
  const [listingTab, setListingTab] = useState("seo_title");
  const [comparePosition, setComparePosition] = useState(50);
  const [unitCost, setUnitCost] = useState(DEMO_ANALYSIS.market_card.current_price * 0.56);
  const [targetPrice, setTargetPrice] = useState(DEMO_ANALYSIS.market_card.current_price);
  const [copied, setCopied] = useState("");
  const noticeTimer = useRef(null);

  const market = analysis.market_card;
  const praiseCount = analysis.customer_voice.praised.length;
  const complaintCount = analysis.customer_voice.complaints.length;
  const signalCount = praiseCount + complaintCount;
  const positiveScore = signalCount ? Math.round((praiseCount / signalCount) * 100) : 0;
  const positiveMargin = targetPrice > 0 ? ((targetPrice - unitCost) / targetPrice) * 100 : 0;
  const monthlyExtraProfit = Math.round((targetPrice - (market.current_price || targetPrice)) * 100);
  const sliderMin = Math.max(1, Math.floor((market.min_price || targetPrice * 0.75) * 0.75));
  const sliderMax = Math.max(sliderMin + 1, Math.ceil((market.max_price || targetPrice * 1.25) * 1.25));
  const pricePosition = market.avg_price
    ? targetPrice < market.avg_price * 0.98
      ? "Piyasa ortalamasının altında"
      : targetPrice > market.avg_price * 1.02
        ? "Piyasa ortalamasının üzerinde"
        : "Piyasa ortalamasına yakın"
    : "Karşılaştırma verisi bekleniyor";

  const connectionItems = useMemo(() => {
    if (!connectionResults) return [];
    return [
      ["Scrape.do", connectionResults.scrape_do],
      ["Wiro.ai", connectionResults.wiro],
      ["fal.ai", connectionResults.fal_ai],
    ];
  }, [connectionResults]);

  const notify = (message, kind = "success") => {
    setNotice({ message, kind });
    window.clearTimeout(noticeTimer.current);
    noticeTimer.current = window.setTimeout(() => setNotice(null), kind === "success" ? 4200 : 15_000);
  };

  const checkHealth = async () => {
    try {
      const response = await fetch(`${API_BASE}/api/health`);
      if (response.status === 429) {
        setApiHealth("online");
        return;
      }
      const result = await response.json();
      setApiHealth(response.ok && result.status === "ok" ? "online" : "offline");
    } catch {
      setApiHealth("offline");
    }
  };

  useEffect(() => {
    checkHealth();
    const timer = window.setInterval(checkHealth, 60_000);
    return () => {
      window.clearInterval(timer);
      window.clearTimeout(noticeTimer.current);
    };
  }, []);

  useEffect(() => {
    setTargetPrice(market.current_price || market.avg_price || 0);
    setUnitCost((market.current_price || market.avg_price || 0) * 0.56);
  }, [market.current_price, market.avg_price]);

  useEffect(() => {
    const jobId = analysis.media?.video_job_id;
    if (!jobId || analysis.media.video_status !== "processing") return undefined;
    let active = true;
    const poll = async () => {
      try {
        const response = await fetch(`${API_BASE}/api/video-status/${encodeURIComponent(jobId)}`);
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || "Video durumu alınamadı.");
        if (!active) return;
        setAnalysis((current) => ({
          ...current,
          media: { ...current.media, ...result },
        }));
        if (result.status === "completed" || result.status === "failed") {
          window.clearInterval(timer);
        }
      } catch (error) {
        if (active) {
          setAnalysis((current) => ({
            ...current,
            media: { ...current.media, video_status: "failed" },
          }));
          notify(error.message || "Video durumu alınamadı.", "error");
        }
        window.clearInterval(timer);
      }
    };
    const timer = window.setInterval(poll, 15_000);
    poll();
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [analysis.media?.video_job_id, analysis.media?.video_status]);

  const testConnections = async () => {
    setTesting(true);
    setConnectionsOpen(true);
    let backendReached = false;
    try {
      const response = await fetch(`${API_BASE}/api/test-connections`, { method: "POST" });
      backendReached = true;
      setApiHealth(response.ok || response.status === 429 ? "online" : "offline");
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || "Sponsor testi başarısız.");
      setConnectionResults(result);
      const allOk = Object.values(result).every((item) => item.ok);
      notify(allOk ? "Üç sponsor bağlantısı da hazır." : "Sponsor bağlantı sonuçları güncellendi.", allOk ? "success" : "warning");
    } catch (error) {
      if (!backendReached) setApiHealth("offline");
      notify(error.message || "Backend'e ulaşılamadı.", "error");
    } finally {
      setTesting(false);
    }
  };

  const rememberAnalysis = (nextAnalysis, nextUrl, nextName) => {
    const nextHistory = [
      {
        id: `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`,
        product_name: nextName,
        url: nextUrl,
        created_at: new Date().toISOString(),
        analysis: nextAnalysis,
      },
      ...history.filter((item) => item.url !== nextUrl),
    ].slice(0, 10);
    try {
      localStorage.setItem(HISTORY_KEY, JSON.stringify(nextHistory));
      setHistory(nextHistory);
    } catch (error) {
      console.warn("Analiz geçmişi kaydedilemedi:", error);
      notify("Analiz tamamlandı; tarayıcı geçmişine kaydedilemedi.", "warning");
    }
  };

  const analyzeProduct = async (event) => {
    event.preventDefault();
    setAnalyzing(true);
    let backendReached = false;
    try {
      const response = await fetch(`${API_BASE}/api/analyze`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, product_name: productName }),
      });
      backendReached = true;
      setApiHealth(response.ok || response.status === 429 ? "online" : "offline");
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || `Analiz tamamlanamadı (HTTP ${response.status}).`);
      const cached = (result.sources || []).some((source) => source.kind === "cache");
      const localFallback = (result.sources || []).some((source) => source.kind === "fallback");
      setAnalysis(result);
      setIsDemo(false);
      setIsCached(cached);
      rememberAnalysis(result, url, productName || result.product_title);
      notify(
        cached
          ? "Canlı kaynaklar erişilemedi; son başarılı kit açıldı."
          : localFallback
            ? "Wiro yanıtı zamanında gelmedi; yerel analiz tamamlandı ve medya üretimi başlatıldı."
            : "Canlı ürün analizi tamamlandı.",
        localFallback ? "warning" : "success",
      );
    } catch (error) {
      if (!backendReached) setApiHealth("offline");
      notify(`${error.message || "Canlı analiz tamamlanamadı."} Demo satış kiti ekranda tutuldu.`, "warning");
    } finally {
      setAnalyzing(false);
    }
  };

  const selectPreset = (product) => {
    setProductName(product.label);
    setUrl(product.url);
    setProductsOpen(false);
    notify(`${product.label} bağlantısı forma eklendi.`);
  };

  const openHistoryItem = (item) => {
    setAnalysis(item.analysis);
    setProductName(item.product_name);
    setUrl(item.url);
    setIsDemo(false);
    setIsCached((item.analysis.sources || []).some((source) => source.kind === "cache"));
    setHistoryOpen(false);
    setTargetPrice(item.analysis.market_card.current_price || item.analysis.market_card.avg_price || 0);
    notify(`${item.product_name} geçmişten yüklendi.`);
  };

  const copyText = async (text, label) => {
    try {
      await navigator.clipboard.writeText(text || "");
      setCopied(label);
      window.setTimeout(() => setCopied(""), 1600);
    } catch {
      notify("Panoya kopyalanamadı; tarayıcı izinlerini kontrol edin.", "error");
    }
  };

  const exportPdf = async () => {
    setExportingPdf(true);
    let sceneImage = null;
    let imageWarning = "";
    try {
      if (isDemo) {
        sceneImage = { svg: artworkSvg("lifestyle"), fit: [500, 300] };
      } else if (analysis.media.lifestyle_image_url) {
        try {
          sceneImage = { image: await loadPdfImage(analysis.media.lifestyle_image_url), fit: [500, 300] };
        } catch (error) {
          console.warn("PDF lifestyle image unavailable:", error);
          imageWarning = "Kullanım görseli PDF'e eklenemedi; bağlantısı rapora eklendi.";
        }
      }

      const content = [
        { text: "NeuroMerce", style: "brand" },
        { text: analysis.product_title, style: "title", margin: [0, 3, 0, 4] },
        { text: `${sourceBadge} · ${new Date().toLocaleDateString("tr-TR")}`, style: "muted", margin: [0, 0, 0, 14] },
        { text: "1. Pazar kartı", style: "section" },
        {
          columns: [
            { width: "*", stack: [{ text: "MEVCUT FİYAT", style: "label" }, { text: formatTry(market.current_price), style: "metric" }] },
            { width: "*", stack: [{ text: "MİN–MAKS", style: "label" }, { text: `${formatTry(market.min_price)} – ${formatTry(market.max_price)}`, style: "metric" }] },
            { width: "*", stack: [{ text: "ORTALAMA", style: "label" }, { text: formatTry(market.avg_price), style: "metric" }] },
          ],
          columnGap: 12,
          margin: [0, 3, 0, 8],
        },
        { text: `${market.position_label || "Fiyat konumu belirlenemedi"} · ${market.competitors.length} karşılaştırmalı kaynak`, style: "body", margin: [0, 0, 0, 8] },
      ];

      if (market.competitors.length) {
        content.push({
          table: {
            headerRows: 1,
            widths: ["*", 75, 90],
            body: [
              [{ text: "Mağaza", style: "tableHeader" }, { text: "Fiyat", style: "tableHeader" }, { text: "Stok", style: "tableHeader" }],
              ...market.competitors.slice(0, 8).map((item) => [
                { text: item.name, link: item.url, color: "#27734d" },
                formatTry(item.price),
                item.stock_status || "Bilinmiyor",
              ]),
            ],
          },
          layout: "lightHorizontalLines",
          margin: [0, 0, 0, 8],
        });
      }

      const addVoiceGroup = (title, items, renderItem) => {
        content.push({ text: title, style: "subsection", margin: [0, 7, 0, 3] });
        if (!items.length) {
          content.push({ text: "Bu analizde doğrulanmış içerik bulunamadı.", style: "muted", margin: [0, 0, 0, 4] });
          return;
        }
        items.slice(0, 3).forEach((item, index) => {
          content.push({ text: `${index + 1}. ${renderItem(item)}`, style: "body", margin: [0, 2, 0, 2] });
          if (item.source_urls?.length) {
            content.push({
              text: item.source_urls.map((url, sourceIndex) => ({
                text: `${sourceIndex ? " · " : ""}Kaynak ${sourceIndex + 1}`,
                link: url,
                color: "#27734d",
              })),
              style: "small",
              margin: [12, 0, 0, 3],
            });
          }
        });
      };

      content.push({ text: "2. Müşteri sesi", style: "section" });
      addVoiceGroup("Övülenler", analysis.customer_voice.praised || [], (item) => item.text);
      addVoiceGroup("Şikâyetler", analysis.customer_voice.complaints || [], (item) =>
        `${item.text}${item.preventive_action ? ` — Aksiyon: ${item.preventive_action}` : ""}`,
      );
      addVoiceGroup("Sık sorulanlar", analysis.customer_voice.faqs || [], (item) => `${item.question} — ${item.answer}`);

      content.push({ text: "3. Kaynak izi", style: "section" });
      if (analysis.sources.length) {
        analysis.sources.slice(0, 10).forEach((source) => {
          content.push({
            text: [{ text: `${source.label}: `, bold: true }, { text: source.url, link: source.url, color: "#27734d" }],
            style: "small",
            margin: [0, 2, 0, 3],
          });
        });
      } else {
        content.push({ text: "Kaynak bilgisi bulunamadı.", style: "muted" });
      }

      content.push(
        { text: "4. Ürün sayfası metni", style: "section" },
        { text: "Başlık", style: "label" },
        { text: analysis.listing_copy.seo_title, style: "subsection", margin: [0, 2, 0, 6] },
        { text: "Kısa açıklama", style: "label" },
        { text: analysis.listing_copy.short_description, style: "body", margin: [0, 2, 0, 7] },
        { text: analysis.listing_copy.top_faq_question, style: "subsection", margin: [0, 3, 0, 2] },
        { text: analysis.listing_copy.top_faq_answer, style: "body" },
        { text: analysis.listing_copy.ad_hook, style: "body", italics: true, margin: [0, 7, 0, 0] },
        { text: "5. Ürün kullanım görseli", style: "section", pageBreak: "before" },
      );

      if (sceneImage) {
        content.push(sceneImage);
      } else {
        content.push({ text: "Kullanım görseli bu analizde mevcut değil.", style: "muted" });
      }
      if (analysis.media.lifestyle_image_url && !isDemo) {
        content.push({
          text: "Kullanım sahnesini aç",
          link: analysis.media.lifestyle_image_url,
          style: "link",
          margin: [0, 5, 0, 0],
        });
      }

      content.push(
        { text: "6. Ürün videosu", style: "section", margin: [0, 16, 0, 5] },
        { text: `Durum: ${analysis.media.video_status || "bilinmiyor"}`, style: "body" },
      );
      if (analysis.media.video_url) {
        content.push({ text: "Videoyu aç / indir", link: analysis.media.video_url, style: "link", margin: [0, 4, 0, 0] });
      } else {
        content.push({ text: "Video henüz hazır değil; üretim tamamlandığında dashboard'dan indirebilirsiniz.", style: "muted" });
      }

      const filenameBase = analysis.product_title
        .replace(/[<>:"/\\|?*\u0000-\u001f]/g, "")
        .trim()
        .replace(/\s+/g, "-")
        .slice(0, 60) || "urun";
      const docDefinition = {
        info: { title: `NeuroMerce - ${analysis.product_title} Satış Kiti`, author: "NeuroMerce" },
        pageSize: "A4",
        pageMargins: [42, 42, 42, 48],
        content,
        defaultStyle: { font: "Roboto", fontSize: 9, color: "#344238", lineHeight: 1.3 },
        styles: {
          brand: { fontSize: 11, bold: true, color: "#17684a", characterSpacing: 0.6 },
          title: { fontSize: 20, bold: true, color: "#203329" },
          section: { fontSize: 13, bold: true, color: "#216b49", margin: [0, 13, 0, 6] },
          subsection: { fontSize: 10, bold: true, color: "#33483a" },
          label: { fontSize: 7, bold: true, color: "#8b9790", characterSpacing: 0.5 },
          metric: { fontSize: 11, bold: true, color: "#2f6848", margin: [0, 3, 0, 0] },
          tableHeader: { bold: true, color: "#44584a", fillColor: "#f1f6f1" },
          body: { fontSize: 9, color: "#536258" },
          small: { fontSize: 7, color: "#78867e" },
          muted: { fontSize: 8, color: "#839087" },
          link: { fontSize: 9, color: "#27734d", decoration: "underline" },
        },
        footer: (pageNumber, pageCount) => ({
          text: `NeuroMerce · ${pageNumber} / ${pageCount}`,
          alignment: "right",
          margin: [0, 16, 42, 0],
          fontSize: 7,
          color: "#8b9790",
        }),
      };

      const pdfMake = await getPdfMake();
      pdfMake.createPdf(docDefinition).download(`NeuroMerce-${filenameBase}-satis-kiti.pdf`, () => {
        setExportingPdf(false);
        notify(
          imageWarning ? `PDF indirildi. ${imageWarning}` : "Satış kiti PDF'i indirildi.",
          imageWarning ? "warning" : "success",
        );
      });
    } catch (error) {
      console.error("PDF export failed:", error);
      setExportingPdf(false);
      notify(`PDF oluşturulamadı: ${error.message || "Beklenmeyen bir hata oluştu."}`, "error");
    }
  };

  const downloadStudioAsset = async (kind) => {
    const isVideo = kind === "video";
    const isOriginal = kind === "original";
    const fileUrl = isVideo ? analysis.media.video_url : isOriginal ? analysis.original_image_url : analysis.media.lifestyle_image_url;
    const demoVariant = isOriginal ? "original" : "lifestyle";
    try {
      if (isVideo && isDemo) {
        await downloadMedia("", "stanley-demo-video-poster.svg", "demo", "lifestyle");
        notify("Demo video kapak görseli indirildi.");
      } else {
        await downloadMedia(fileUrl, isVideo ? "product-showcase.mp4" : isOriginal ? "product-original" : "product-lifestyle", isDemo ? "demo" : "live", demoVariant);
        notify(isVideo ? "Video indirme başladı." : "Görsel indirme başladı.");
      }
    } catch (error) {
      notify(error.message || "Medya indirilemedi.", "error");
    }
  };

  const activeVoice = analysis.customer_voice[voiceTab] || [];
  const listingContent = listingTab === "faq"
    ? `${analysis.listing_copy.top_faq_question}\n${analysis.listing_copy.top_faq_answer}`
    : analysis.listing_copy[listingTab] || "";
  const isLocalFallback = (analysis.sources || []).some((source) => source.kind === "fallback");
  const sourceBadge = isDemo
    ? "DEMO · ÖRNEK VERİ"
    : isCached
      ? "ÖNBELLEK · SON BAŞARILI"
      : isLocalFallback
        ? "YEREL YEDEK ANALİZ"
        : "CANLI ANALİZ";

  return (
    <main className="cockpit">
      <header className="topbar no-print">
        <a className="brand" href="#" aria-label="NeuroMerce ana sayfa">
          <span className="brand-symbol"><Radar size={19} /></span>
          <span>NeuroMerce</span>
          <span className="brand-divider" />
          <span className="brand-workspace">Growth Cockpit</span>
        </a>
        <nav className="topbar-nav" aria-label="Sayfa gezinme">
          <button className={`page-tab ${currentPage === "dashboard" ? "active" : ""}`} onClick={() => setCurrentPage("dashboard")} aria-current={currentPage === "dashboard" ? "page" : undefined}>
            <BarChart3 size={14} /> Dashboard
          </button>
          <button className={`page-tab ${currentPage === "summary" ? "active" : ""}`} onClick={() => setCurrentPage("summary")} aria-current={currentPage === "summary" ? "page" : undefined}>
            <Activity size={14} /> Hızlı özet
          </button>
        </nav>
        <div className="topbar-actions">
          <span className={`health-pill ${apiHealth}`}>
            <span className="status-dot" />
            {apiHealth === "online" ? "API bağlantısı aktif" : apiHealth === "offline" ? "API çevrimdışı" : "API kontrol ediliyor"}
          </span>
          <div className="dropdown-wrap">
            <button className="top-action" onClick={() => { setProductsOpen((open) => !open); setConnectionsOpen(false); }}>
              <Sparkles size={15} /> Hızlı test ürünleri <ChevronDown size={14} />
            </button>
            {productsOpen && (
              <div className="dropdown-menu product-menu">
                <div className="dropdown-heading">Bir ürün seç, bağlantıyı doldur</div>
                {PRODUCT_PRESETS.map((product) => (
                  <button key={product.label} onClick={() => selectPreset(product)}>
                    <PackageCheck size={15} /><span>{product.label}</span><ArrowRight size={13} />
                  </button>
                ))}
              </div>
            )}
          </div>
          <button className="top-action history-trigger" onClick={() => setHistoryOpen(true)}>
            <FileClock size={15} /> Analiz geçmişi <span className="history-count">{history.length}</span>
          </button>
          <div className="dropdown-wrap connection-wrap">
            <button className="icon-action" aria-label="Sponsor bağlantılarını test et" title="Sponsor bağlantılarını test et" onClick={testConnections} disabled={testing}>
              {testing ? <LoaderCircle className="spin" size={16} /> : <RefreshCw size={16} />}
            </button>
            {connectionsOpen && (
              <div className="dropdown-menu connection-menu">
                <div className="dropdown-heading">Sponsor bağlantıları</div>
                {!connectionResults && <p className="menu-hint">Gerçek servis ping’i için yenile simgesine basın.</p>}
                {connectionItems.map(([name, result]) => (
                  <div className="connection-row" key={name}>
                    <span className={`connection-dot ${result?.ok ? "ok" : "bad"}`} />
                    <div><strong>{name}</strong><small>{result?.message || "Kontrol bekleniyor"}</small></div>
                    {result?.ok && <Check size={14} />}
                  </div>
                ))}
                <button className="menu-refresh" onClick={testConnections}><RefreshCw size={13} /> Bağlantıları yeniden test et</button>
              </div>
            )}
          </div>
        </div>
      </header>

      {notice && <div className={`toast no-print ${notice.kind}`} role="status"><span className="toast-icon">{notice.kind === "success" ? <Check size={15} /> : <TriangleAlert size={15} />}</span>{notice.message}<button onClick={() => setNotice(null)} aria-label="Bildirimi kapat"><X size={14} /></button></div>}

      {currentPage === "summary" ? (
        <QuickSummaryPage
          analysis={analysis}
          sourceBadge={sourceBadge}
          copied={copied === "quick-copy"}
          onCopy={() => copyText(
            `${analysis.listing_copy.seo_title}\n\n${analysis.listing_copy.short_description}`,
            "quick-copy",
          )}
        />
      ) : (
        <>
      <section className="workspace-head">
        <div className="workspace-title">
          <div className="crumb"><span>ÇALIŞMA ALANI</span><span className="crumb-slash">/</span><span>GROWTH COCKPIT</span></div>
          <div className="title-line">
            <div>
              <h1>Ürün büyüme merkezi</h1>
              <p>Pazar sinyallerini ölçülebilir satış aksiyonlarına dönüştürün.</p>
            </div>
            <span className={`source-badge ${isDemo ? "demo" : isCached ? "cached" : isLocalFallback ? "fallback" : "live"}`}>
              <span /> {sourceBadge}
            </span>
          </div>
        </div>
        <form className="analysis-form no-print" onSubmit={analyzeProduct}>
          <div className="form-product">
            <label htmlFor="product-name">ÜRÜN</label>
            <input id="product-name" value={productName} onChange={(event) => setProductName(event.target.value)} placeholder="Örn. Stanley Classic 1.0 L" maxLength={200} />
          </div>
          <div className="form-url">
            <label htmlFor="product-url">ÜRÜN SAYFASI URL'Sİ</label>
            <div className="url-field"><Search size={16} /><input id="product-url" type="url" required value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://magaza.com/urun/..." /><button className="analyze-button" disabled={analyzing}>{analyzing ? <LoaderCircle className="spin" size={15} /> : <Sparkles size={15} />}{analyzing ? "Taranıyor" : "Canlı analiz"}</button></div>
          </div>
        </form>
      </section>

      <section className="dashboard">
        <div className="section-title-row no-print">
          <div><div className="eyebrow">ÖZET GÖRÜNÜM</div><h2>{analysis.product_title}</h2></div>
          <div className="report-actions"><span className="updated-note"><Activity size={14} /> {isDemo ? "Örnek senaryo" : isCached ? "Yerel önbellek" : isLocalFallback ? "Yerel yedek analiz" : "Canlı analiz"}</span><button className="print-button" onClick={exportPdf} disabled={exportingPdf}>{exportingPdf ? <LoaderCircle className="spin" size={15} /> : <ArrowDownToLine size={15} />}{exportingPdf ? "PDF hazırlanıyor" : "PDF olarak indir"}</button></div>
        </div>
        <div className="print-heading print-only">
          <div><h1>NeuroMerce · Yönetici Raporu</h1><p>{analysis.product_title} · {isDemo ? "Demo verisi · canlı araştırma değildir" : isCached ? "Önbellekten yüklenen son başarılı analiz" : isLocalFallback ? "Canlı kaynaklar · yerel yedek analiz motoru" : "Canlı ürün analizi"}</p></div>
          <span>{new Date().toLocaleDateString("tr-TR")}</span>
        </div>

        <div className="kpi-grid">
          <KpiCard icon={<TrendingUp size={17} />} label="PAZAR KONUMU" value={market.position_label || "—"} detail={priceDifference(market.current_price, market.avg_price)} tone="green" />
          <KpiCard icon={<Heart size={17} />} label="POZİTİF SİNYAL" value={`${positiveScore}%`} detail={`${praiseCount} övgü · ${complaintCount} risk sinyali`} tone="rose" progress={positiveScore} />
          <KpiCard icon={<ShieldCheck size={17} />} label="İADE RİSKİ" value={complaintCount >= 3 ? "Orta · yönetilebilir" : "Düşük"} detail={`${complaintCount} önleyici içerik aksiyonu`} tone="amber" />
          <KpiCard icon={<Wallet size={17} />} label="TİCARİ FIRSAT" value={formatTry(analysis.roi_savings_try)} detail="Tahmini ajans tasarrufu · TRY" tone="blue" />
        </div>

        <div className="bento-grid">
          <section className="bento-card market-panel span-8">
            <CardHeader icon={<BarChart3 size={17} />} eyebrow="PAZAR İSTİHBARATI" title="Fiyat & kâr simülatörü" />
            <div className="market-topline">
              <div className="market-range-summary">
                <span>PİYASA ARALIĞI</span>
                <strong>{formatTry(market.min_price)} <i /> {formatTry(market.max_price)}</strong>
                <small>Ortalama {formatTry(market.avg_price)}</small>
              </div>
              <div className="current-price"><span>MEVCUT FİYAT</span><strong>{formatTry(market.current_price)}</strong></div>
            </div>
            <div className="price-track-wrap">
              <div className="price-track-labels"><span>En düşük</span><span>Ortalama</span><span>En yüksek</span></div>
              <div className="price-track"><span className="average-marker" /><span className="current-marker" style={{ left: marketPosition(market.current_price, market.min_price, market.max_price) }} /></div>
            </div>
            <div className="market-lower">
              <div className="competitor-table">
                <div className="table-title"><span>Rakip mağazalar</span><span>{market.competitors.length} kaynak</span></div>
                <div className="table-head"><span>MAĞAZA / STOK</span><span>FİYAT</span></div>
                {market.competitors.map((competitor, index) => (
                  <a className="competitor-row" href={competitor.url} target="_blank" rel="noreferrer" key={`${competitor.url}-${competitor.name}-${index}`}>
                    <span className="competitor-name"><b>{competitor.name}</b><small><span className={stockTone(competitor.stock_status)} />{competitor.stock_status}</small></span>
                    <strong>{formatTry(competitor.price)}</strong>
                    <ArrowUpRight size={13} />
                  </a>
                ))}
                {!market.competitors.length && <p className="empty-table">Canlı fiyat karşılaştırması bulunamadı.</p>}
              </div>
              <div className="simulator">
                <div className="simulator-title"><span><Tag size={15} /> Fiyat & kâr simülatörü</span><span className="live-calc">CANLI HESAP</span></div>
                <label className="cost-input-label">Birim maliyet <span>₺</span></label>
                <div className="cost-field"><span>₺</span><input type="number" min="0" step="1" value={Math.round(unitCost)} onChange={(event) => setUnitCost(Number(event.target.value))} aria-label="Birim maliyet, Türk lirası" /></div>
                <div className="target-price-line"><span>Hedef satış fiyatı</span><strong>{formatTry(targetPrice)}</strong></div>
                <input className="price-slider" type="range" min={sliderMin} max={sliderMax} step="1" value={Math.min(sliderMax, Math.max(sliderMin, targetPrice))} onChange={(event) => setTargetPrice(Number(event.target.value))} aria-label="Hedef satış fiyatı" />
                <div className="simulator-stats">
                  <div><span>NET KÂR MARJI</span><strong className={positiveMargin < 0 ? "negative" : ""}>{positiveMargin.toFixed(1)}%</strong></div>
                  <div><span>PAZAR KONUMU</span><strong>{pricePosition}</strong></div>
                </div>
                <div className={`extra-profit ${monthlyExtraProfit < 0 ? "loss" : ""}`}><span>TAHMİNİ AYLIK EKSTRA KÂR <small>· 100 adet/ay varsayımı</small></span><strong>{formatTry(monthlyExtraProfit)}</strong></div>
              </div>
            </div>
          </section>

          <section className="bento-card source-panel span-4">
            <CardHeader icon={<Radar size={17} />} eyebrow="DOĞRULANABİLİR VERİ" title="Kaynak izi" />
            <p className="panel-intro">Pazar sinyallerinin geldiği sayfalar</p>
            <div className="source-list">
              {analysis.sources.map((source, index) => (
                <a className="source-item" key={`${source.url}-${index}`} href={source.url} target="_blank" rel="noreferrer">
                  <span className="source-icon">{source.kind === "cache" ? <FileClock size={15} /> : <ExternalLink size={15} />}</span>
                  <span><b>{source.label}</b><small>{source.kind === "demo" ? "Demo · doğrulanmamış kaynak" : source.kind === "cache" ? "Yerel başarılı analiz" : source.kind === "fallback" ? "Wiro yanıtı yok · yerel analiz motoru" : source.url}</small></span>
                  <ArrowUpRight size={14} />
                </a>
              ))}
            </div>
            <div className="privacy-note"><ShieldCheck size={15} /><span>Yorum metni ve puan kullanılır. İsim, profil ve kullanıcı adı analiz edilmez.</span></div>
            <div className="recommendation"><div><Sparkles size={14} /> TİCARİ ÖNERİ</div><p>{analysis.commercial_recommendation}</p></div>
          </section>

          <section className="bento-card growth-panel span-6">
            <CardHeader icon={<MessageSquareText size={17} />} eyebrow="KVKK UYUMLU · MÜŞTERİ SESİ" title="Müşterilerin söylediği" />
            <div className="tab-list" role="tablist" aria-label="Müşteri sesi bölümleri">
              {GROWTH_TABS.map((tab) => {
                const Icon = tab.icon;
                return <button role="tab" aria-selected={voiceTab === tab.id} className={voiceTab === tab.id ? "tab active" : "tab"} key={tab.id} onClick={() => setVoiceTab(tab.id)}><Icon size={14} />{tab.label}<span>{analysis.customer_voice[tab.id]?.length || 0}</span></button>;
              })}
            </div>
            <div className="tab-content">
              {activeVoice.length ? activeVoice.map((item, index) => {
                const text = voiceTab === "faqs" ? `${item.question}\n${item.answer}` : `${item.text}${item.preventive_action ? `\nÖnleyici aksiyon: ${item.preventive_action}` : ""}`;
                const title = voiceTab === "faqs" ? item.question : item.text;
                return <div className="voice-item" key={`${title}-${index}`}><div className="voice-item-main"><span className="item-index">{String(index + 1).padStart(2, "0")}</span><div className="voice-item-copy"><strong>{title}{item.rating != null && <span className="review-rating"> · Puan: {item.rating}</span>}</strong>{voiceTab === "faqs" && <p>{item.answer}</p>}{item.preventive_action && <p className="preventive"><ShieldCheck size={13} />{item.preventive_action}</p>}<SourceLinks urls={item.source_urls} /></div><button className="copy-icon" onClick={() => copyText(text, `voice-${index}`)} aria-label="Metni kopyala">{copied === `voice-${index}` ? <Check size={14} /> : <Copy size={14} />}</button></div></div>;
              }) : <div className="empty-tab"><MessageSquareText size={19} /><span>Bu bölümde kullanılabilir sinyal bulunamadı.</span></div>}
            </div>
            <div className="print-voice-content print-only">
              {GROWTH_TABS.map((tab) => (
                <div className="print-voice-group" key={tab.id}>
                  <h4>{tab.label}</h4>
                  {(analysis.customer_voice[tab.id] || []).map((item, index) => {
                    const title = tab.id === "faqs" ? item.question : item.text;
                    const supportingText = tab.id === "faqs" ? item.answer : item.preventive_action;
                    return <p key={`${title}-${index}`}><b>{title}</b>{supportingText ? ` — ${supportingText}` : ""}</p>;
                  })}
                </div>
              ))}
            </div>
            {isDemo && <p className="demo-caption"><span /> Örnek müşteri sinyalleri · canlı yorum verisi değildir.</p>}
          </section>

          <section className="bento-card listing-panel span-6">
            <CardHeader icon={<Sparkles size={17} />} eyebrow="DÖNÜŞÜM ODAKLI METİN" title="Satışa hazır ilan" />
            <div className="tab-list listing-tabs" role="tablist" aria-label="İlan metni bölümleri">
              {LISTING_TABS.map((tab) => <button role="tab" aria-selected={listingTab === tab.id} className={listingTab === tab.id ? "tab active" : "tab"} key={tab.id} onClick={() => setListingTab(tab.id)}>{tab.label}</button>)}
            </div>
            <div className="listing-copy-area">
              <div className="copy-area-head"><span>{listingTab === "seo_title" ? "SEO BAŞLIĞI" : listingTab === "ad_hook" ? "REKLAM KANCASI" : listingTab === "faq" ? "EN SIK SORULAN SORU" : "ÜRÜN AÇIKLAMASI"}</span><button className="copy-button" onClick={() => copyText(listingContent, `listing-${listingTab}`)}>{copied === `listing-${listingTab}` ? <Check size={13} /> : <Clipboard size={13} />}{copied === `listing-${listingTab}` ? "Kopyalandı" : "Kopyala"}</button></div>
              <div className={`listing-text ${listingTab === "seo_title" ? "seo-text" : ""}`}>{listingContent}</div>
              {listingTab === "seo_title" && <div className="character-count"><span>SEO başlığı karakter sayısı</span><b className={analysis.listing_copy.seo_title.length > 60 ? "over-limit" : ""}>{analysis.listing_copy.seo_title.length}<i>/60</i></b></div>}
              <div className="copy-tip"><ShieldCheck size={13} /> Metin müşteri içgörülerine göre hazırlandı; yayın öncesi ürün özellikleriyle doğrulayın.</div>
            </div>
            <div className="print-listing-content print-only">
              {LISTING_TABS.map((tab) => {
                const text = tab.id === "faq"
                  ? `${analysis.listing_copy.top_faq_question}\n${analysis.listing_copy.top_faq_answer}`
                  : analysis.listing_copy[tab.id];
                return <div className="print-copy-block" key={tab.id}><h4>{tab.label}</h4><p>{text}</p></div>;
              })}
            </div>
          </section>

          <section className="studio-panel span-12">
            <div className="studio-head">
              <div><div className="studio-eyebrow"><span /> FAL.AI CREATIVE STUDIO</div><h2>Ürününüzü sahneye taşıyın</h2><p>Orijinal ürün detayları korunarak kullanım görseli ve kısa tanıtım videosu.</p></div>
              <span className="studio-model"><Sparkles size={13} /> CREATIVE ASSETS</span>
            </div>
            <Studio
              analysis={analysis}
              isDemo={isDemo}
              comparePosition={comparePosition}
              setComparePosition={setComparePosition}
              onDownload={downloadStudioAsset}
            />
          </section>
        </div>

        <footer className="dashboard-footer no-print"><span><ShieldCheck size={14} /> KVKK: kişi adı/profil verisi alınmaz ve saklanmaz.</span><span>NeuroMerce · Growth Cockpit <b>v0.2</b></span></footer>
      </section>
        </>
      )}

      {historyOpen && (
        <div className="drawer-backdrop no-print" onClick={() => setHistoryOpen(false)} role="presentation">
          <aside className="history-drawer" onClick={(event) => event.stopPropagation()} aria-label="Analiz geçmişi">
            <div className="drawer-head"><div><span className="eyebrow">TARAYICI HAFIZASI</span><h2>Analiz geçmişi</h2></div><button className="icon-action" onClick={() => setHistoryOpen(false)} aria-label="Geçmişi kapat"><X size={17} /></button></div>
            <p className="drawer-description">Son 10 analiz bu tarayıcıda saklanır. Veriler başka bir servise gönderilmez.</p>
            {history.length ? <div className="history-list">{history.map((item) => <button className="history-entry" key={item.id} onClick={() => openHistoryItem(item)}><span className="history-entry-icon"><PackageCheck size={16} /></span><span><b>{item.product_name}</b><small><Clock3 size={12} />{new Date(item.created_at).toLocaleString("tr-TR")}</small></span><ArrowRight size={15} /></button>)}</div> : <div className="history-empty"><FileClock size={22} /><p>Henüz canlı analiz yok.</p><small>Yeni bir ürün analizi tamamlandığında burada görünecek.</small></div>}
            <div className="drawer-foot"><ShieldCheck size={14} /> Yalnızca bu cihazda</div>
          </aside>
        </div>
      )}
    </main>
  );
}

function QuickSummaryPage({ analysis, sourceBadge, copied, onCopy }) {
  const market = analysis.market_card;
  const voice = analysis.customer_voice;
  const praises = voice.praised || [];
  const complaints = voice.complaints || [];
  const faqs = voice.faqs || [];
  const competitors = market.competitors || [];
  const sources = (analysis.sources || []).slice(0, 3);
  const inStockCount = competitors.filter((competitor) => {
    const status = (competitor.stock_status || "").toLowerCase();
    return /(in.?stock|stokta|available)/.test(status) && !/(out.?of.?stock|stokta yok|tükendi|unavailable)/.test(status);
  }).length;
  const outOfStockCount = competitors.filter((competitor) =>
    /(out.?of.?stock|stokta yok|tükendi|unavailable)/i.test(competitor.stock_status || ""),
  ).length;

  return (
    <section className="quick-page">
      <div className="quick-page-heading">
        <div>
          <span className="eyebrow">HIZLI ÜRÜN BRİFİ</span>
          <h1>{analysis.product_title}</h1>
          <p>Önemli pazar ve müşteri sinyalleri, tek bakışta.</p>
        </div>
        <span className={`source-badge ${sourceBadge.startsWith("DEMO") ? "demo" : sourceBadge.startsWith("ÖNBELLEK") ? "cached" : sourceBadge.startsWith("YEREL") ? "fallback" : "live"}`}>
          <span /> {sourceBadge}
        </span>
      </div>

      <div className="quick-grid">
        <article className="quick-card">
          <div className="quick-card-title"><span className="quick-card-icon"><BarChart3 size={16} /></span><div><span>PAZAR</span><h2>Fiyat görünümü</h2></div></div>
          <div className="quick-current-price"><strong>{formatTry(market.current_price)}</strong><span>Mevcut fiyat</span></div>
          <div className="quick-price-range">
            <div><span>Piyasa aralığı</span><strong>{formatTry(market.min_price)} – {formatTry(market.max_price)}</strong></div>
            <div><span>Ortalama</span><strong>{formatTry(market.avg_price)}</strong></div>
          </div>
          <p className="quick-takeaway">{market.position_label || "Fiyat konumu belirlenemedi"} · {competitors.length} mağaza</p>
          <p className="quick-stock">
            {competitors.length
              ? `${inStockCount} stokta${outOfStockCount ? ` · ${outOfStockCount} stokta yok` : ""}`
              : "Stok karşılaştırması bulunamadı"}
          </p>
        </article>

        <article className="quick-card">
          <div className="quick-card-title"><span className="quick-card-icon"><MessageSquareText size={16} /></span><div><span>MÜŞTERİ SESİ</span><h2>Öne çıkan sinyaller</h2></div></div>
          <div className="quick-voice-item positive"><span>ÖVÜLEN</span><p>{praises[0]?.text || "Doğrulanmış övgü sinyali bulunamadı."}</p></div>
          <div className="quick-voice-item caution"><span>DİKKAT</span><p>{complaints[0]?.text || "Doğrulanmış şikâyet sinyali bulunamadı."}</p></div>
          <p className="quick-takeaway">{praises.length} övgü · {complaints.length} şikâyet{faqs.length ? ` · ${faqs.length} SSS` : ""}</p>
        </article>

        <article className="quick-card">
          <div className="quick-card-title"><span className="quick-card-icon"><ExternalLink size={16} /></span><div><span>KAYNAK İZİ</span><h2>Verinin geldiği yerler</h2></div></div>
          <div className="quick-source-list">
            {sources.length ? sources.map((source, index) => (
              <a href={source.url} target="_blank" rel="noreferrer" key={`${source.url}-${index}`} title={source.url}>
                <span><b>{source.label}</b><small>{source.url.replace(/^https?:\/\//i, "")}</small></span><ArrowUpRight size={14} />
              </a>
            )) : <p className="quick-muted">Kaynak bilgisi yok.</p>}
          </div>
        </article>

        <article className="quick-card quick-copy-card">
          <div className="quick-card-title"><span className="quick-card-icon"><Sparkles size={16} /></span><div><span>ÜRÜN SAYFASI METNİ</span><h2>Yayına hazır kısa metin</h2></div></div>
          <strong className="quick-copy-title">{analysis.listing_copy.seo_title}</strong>
          <p className="quick-copy-description">{analysis.listing_copy.short_description}</p>
          {faqs[0] && <div className="quick-faq"><b>{faqs[0].question}</b><p>{faqs[0].answer}</p></div>}
          <button className="quick-copy-button" onClick={onCopy}><Copy size={13} />{copied ? "Kopyalandı" : "Başlık ve açıklamayı kopyala"}</button>
        </article>
      </div>
    </section>
  );
}

function KpiCard({ icon, label, value, detail, tone, progress }) {
  return <article className={`kpi-card ${tone}`}><div className="kpi-top"><span className="kpi-icon">{icon}</span><span>{label}</span><ArrowUpRight size={14} /></div><strong className="kpi-value">{value}</strong><div className="kpi-detail">{progress != null && <span className="kpi-progress"><i style={{ width: `${progress}%` }} /></span>}{detail}</div></article>;
}

function CardHeader({ icon, eyebrow, title }) {
  return <div className="bento-heading"><span className="panel-icon">{icon}</span><div><span>{eyebrow}</span><h3>{title}</h3></div><button className="panel-menu no-print" aria-label={`${title} paneli`}><Menu size={15} /></button></div>;
}

function SourceLinks({ urls = [] }) {
  const unique = [...new Set(urls)];
  if (!unique.length) return null;
  return <div className="inline-sources">{unique.map((source) => <a key={source} href={source} target="_blank" rel="noreferrer">Kaynak <ArrowUpRight size={11} /></a>)}</div>;
}

function marketPosition(current, minimum, maximum) {
  if (current == null || minimum == null || maximum == null || maximum <= minimum) return "50%";
  return `${Math.max(0, Math.min(100, ((current - minimum) / (maximum - minimum)) * 100))}%`;
}

function priceDifference(current, average) {
  if (current == null || average == null || !average) return "Karşılaştırma verisi bekleniyor";
  const difference = ((current - average) / average) * 100;
  return `${Math.abs(difference).toFixed(1)}% ${difference < 0 ? "ortalamanın altında" : "ortalamanın üzerinde"}`;
}

function stockTone(status = "") {
  const normalized = status.toLowerCase();
  return normalized.includes("out") || normalized.includes("tükendi") ? "out" : normalized.includes("limited") || normalized.includes("sınırlı") ? "limited" : "in";
}

function Studio({ analysis, isDemo, comparePosition, setComparePosition, onDownload }) {
  const [tab, setTab] = useState("image");
  const [mediaError, setMediaError] = useState("");
  const media = analysis.media;
  const original = imageFor(analysis, isDemo ? "demo" : "live", "original");
  const lifestyle = imageFor(analysis, isDemo ? "demo" : "live", "lifestyle");
  const status = media.video_status || "processing";
  const progress = status === "completed" ? 100 : status === "processing" ? 54 : status === "demo" ? 100 : 0;

  const download = async (kind) => {
    setMediaError("");
    try {
      await onDownload(kind);
    } catch (error) {
      setMediaError(error.message);
    }
  };

  return (
    <div className="studio-frame">
      <div className="studio-tabs">
        <button className={tab === "image" ? "studio-tab active" : "studio-tab"} onClick={() => setTab("image")}><ImageIcon size={15} /> Kullanım sahnesi görseli</button>
        <button className={tab === "video" ? "studio-tab active" : "studio-tab"} onClick={() => setTab("video")}><Video size={15} /> 6 sn tanıtım videosu</button>
        <button className={tab === "compare" ? "studio-tab active" : "studio-tab"} onClick={() => setTab("compare")}><ArrowRight size={15} /> Orijinal vs AI</button>
      </div>
      <div className={`studio-content ${tab === "compare" ? "compare-content" : ""}`}>
        {tab === "image" && <div className="studio-image-wrap"><img src={lifestyle} alt="Ürün kullanım sahnesi" /><div className="studio-image-overlay"><span><Sparkles size={14} /> {isDemo ? "DEMO SAHNESİ" : "AI LIFESTYLE"}</span><small>{isDemo ? "Canlı fal.ai çıktısı değildir" : "Ürün fotoğrafından üretildi"}</small></div></div>}
        {tab === "video" && <div className="studio-video-wrap">{media.video_url ? <video controls poster={lifestyle} src={media.video_url} /> : <div className={`video-placeholder ${isDemo ? "demo-preview" : ""}`}><img src={lifestyle} alt="Tanıtım videosu kapak görseli" /><div className="play-control"><Play size={21} fill="currentColor" /></div><div className="video-placeholder-caption"><span>{isDemo ? "DEMO ÖNİZLEMESİ" : status === "failed" ? "VİDEO ÜRETİMİ BAŞARISIZ" : "FAL.AI VİDEO KUYRUĞU"}</span><small>{isDemo ? "Gerçek video üretimi sponsor anahtarlarıyla başlar" : status === "processing" ? "Video işleniyor, durum otomatik yenilenir" : "Tekrar analiz ederek yeni görev başlatın"}</small></div></div>}</div>}
        {tab === "compare" && <div className="compare-stage"><img className="compare-base" src={original} alt="Orijinal ürün görseli" /><img className="compare-overlay" src={lifestyle} alt="AI kullanım sahnesi" style={{ clipPath: `inset(0 ${100 - comparePosition}% 0 0)` }} /><span className="compare-label left">ORİJİNAL</span><span className="compare-label right">AI SAHNESİ</span><span className="compare-divider" style={{ left: `${comparePosition}%` }} /><input type="range" min="0" max="100" value={comparePosition} onChange={(event) => setComparePosition(Number(event.target.value))} aria-label="Orijinal ve AI görsellerini karşılaştır" />{isDemo && <span className="compare-demo-note">Demo illüstrasyonu</span>}</div>}
        <div className="studio-asset-meta"><div><span className="asset-status"><i className={status} />{isDemo ? "Örnek kreatif" : status === "completed" ? "Video hazır" : status === "failed" ? "Üretim başarısız" : "Üretim sürüyor"}</span>{tab === "video" && <div className="asset-progress"><span style={{ width: `${progress}%` }} /></div>}<small>{tab === "video" ? isDemo ? "Örnek · 6 saniye hedef" : `fal.ai · ${status}` : "Ürün formu ve marka detayları korunur"}</small></div><button className="studio-download" disabled={tab === "video" && !isDemo && !media.video_url} onClick={() => download(tab === "video" && media.video_url ? "video" : tab === "compare" ? "original" : "lifestyle")}><Download size={14} />{tab === "video" && media.video_url ? "Videoyu indir" : tab === "video" && isDemo ? "Demo kapağını indir" : tab === "video" ? "Video hazırlanıyor" : isDemo ? "Demo görselini indir" : "Görseli indir"}</button></div>
        {tab === "video" && status === "failed" && media.error_detail && <p className="media-error" role="alert">{media.error_detail}</p>}
        {mediaError && <p className="media-error" role="alert">{mediaError}</p>}
        <div className="print-studio-grid print-only">
          <figure><img src={lifestyle} alt="Ürün kullanım sahnesi" /><figcaption>Kullanım sahnesi görseli</figcaption></figure>
          <figure><img src={lifestyle} alt="Tanıtım videosu kapak görseli" /><figcaption>6 sn tanıtım videosu · {media.video_status}{media.video_url ? ` · ${media.video_url}` : ""}</figcaption></figure>
        </div>
      </div>
    </div>
  );
}

export default App;
