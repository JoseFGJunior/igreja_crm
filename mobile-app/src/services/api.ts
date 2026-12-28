import { AccessOutbox, eventId } from './accessOutbox';
declare const process: { env: Record<string, string | undefined> }; const runtimeLocation = (globalThis as { location?: { hostname?: string; search?: string; pathname?: string; protocol?: string } }).location; const runtimeHost = runtimeLocation?.hostname || 'eloperfeito.net.br'; const pathTenant = runtimeLocation?.pathname?.split('/').filter(Boolean)[0]; const runtimeTenant = new URLSearchParams(runtimeLocation?.search || '').get('tenant') || pathTenant || 'pibcruz'; const runtimeProtocol = runtimeLocation?.protocol || 'https:'; const runtimeApiBase = runtimeLocation?.hostname ? (runtimeProtocol === 'https:' ? runtimeProtocol + '//' + runtimeHost : runtimeProtocol + '//' + runtimeHost + ':8000') : 'https://eloperfeito.net.br'; export const APP_CONFIG = { tenantSlug: runtimeTenant, apiBaseUrl: process.env.EXPO_PUBLIC_API_BASE_URL || runtimeApiBase }; export type Church = { nome_exibicao?: string; nome?: string; descricao?: string; cidade?: string; uf?: string; endereco?: string; horarios_cultos?: string; pix_chave?: string; pix_copia_e_cola?: string; pix_qr_code?: string | null; logo?: string | null; banner_principal?: string | null }; export type Palavra = { compartilhamento?: { texto: string; whatsapp_url: string; instagram: string; igreja: string; assinatura: string; pedido_oracao_url?: string }; data?: string; titulo?: string; texto_biblico?: string; referencia_biblica?: string; reflexao?: string; aplicacao?: string; oracao?: string; tema?: string; traducao?: string; creditos?: string; fonte?: string; licenca?: string; ordem_ciclo?: number; total_ciclo?: number; proxima_atualizacao?: string }; export type Mensagem = { id?: number; data?: string; titulo: string; descricao?: string; youtube_url: string; imagem?: string | null }; export type Evento = { id?: number; titulo: string; descricao?: string; dirigente?: string; pregador?: string; data: string; hora_inicio?: string; hora_fim?: string; local?: string; categoria?: string; imagem?: string | null }; export type HomePayload = { igreja: Church; palavra_dia?: Palavra | null; mensagem_dia?: Mensagem | null; proximos_eventos?: Evento[]; mensagens?: Mensagem[]; avisos?: {id:number;titulo:string;descricao:string}[] }; export async function fetchHome(): Promise<HomePayload> { const response = await fetch(`${APP_CONFIG.apiBaseUrl}/api/mobile/v1/home/?tenant=${APP_CONFIG.tenantSlug}`); if (!response.ok) throw new Error('Não foi possível carregar o conteúdo da igreja.'); return response.json(); } export async function enableWebPush(): Promise<string> {   if (typeof window === 'undefined' || !('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {     throw new Error('Notificações web não são suportadas neste dispositivo.');   }   const swPath = window.location.pathname.startsWith('/app/') ? '/app/sw.js' : '/sw.js';   const registration = await navigator.serviceWorker.register(swPath);   const permission = await Notification.requestPermission();   if (permission !== 'granted') throw new Error('Permissão para notificações não concedida.');   const keyResponse = await fetch(`${APP_CONFIG.apiBaseUrl}/api/mobile/v1/push/public-key/`);   if (!keyResponse.ok) throw new Error('Notificações push ainda não estão configuradas no servidor.');   const { publicKey } = await keyResponse.json() as { publicKey: string };   const subscription = await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlBase64ToUint8Array(publicKey) });   const response = await fetch(`${APP_CONFIG.apiBaseUrl}/api/mobile/v1/push/subscribe/`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ tenant: APP_CONFIG.tenantSlug, subscription: subscription.toJSON() }) });   if (!response.ok) throw new Error('Não foi possível ativar as notificações.');   return 'Notificações ativadas com sucesso.'; }  function urlBase64ToUint8Array(value: string): Uint8Array {   const padding = '='.repeat((4 - value.length % 4) % 4);   const rawData = atob((value + padding).replace(/-/g, '+').replace(/_/g, '/'));   return Uint8Array.from([...rawData].map(char => char.charCodeAt(0))); } export async function fetchEventos(): Promise<Evento[]> { const response = await fetch(`${APP_CONFIG.apiBaseUrl}/api/mobile/v1/eventos/?tenant=${APP_CONFIG.tenantSlug}`); if (!response.ok) throw new Error('Não foi possível carregar os eventos.'); const payload = await response.json() as { eventos?: Evento[] }; return payload.eventos || []; }
let visitanteId: string | null = null;
function storage(): Storage | undefined {
  try { return (globalThis as { localStorage?: Storage }).localStorage; } catch { return undefined; }
}
function getVisitanteId(): string {
  if (visitanteId) return visitanteId;
  try { visitanteId = storage()?.getItem('igreja_crm_visitante_id') || null; } catch { /* blocked storage */ }
  visitanteId ||= `visitante-${eventId()}`;
  try { storage()?.setItem('igreja_crm_visitante_id', visitanteId); } catch { /* anonymous in-memory ID */ }
  return visitanteId;
}
let outbox: AccessOutbox | undefined;
let retry: ReturnType<typeof setTimeout> | undefined;
function pendingAccesses(): AccessOutbox {
  if (!outbox) outbox = new AccessOutbox(storage(), async event => {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      const response = await fetch(`${APP_CONFIG.apiBaseUrl}/api/mobile/v1/acessos/`, {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(event), keepalive: true, signal: controller.signal,
      });
      return response.ok ? 'ok' : response.status === 429 || response.status >= 500 ? 'retry' : 'discard';
    } finally { clearTimeout(timeout); }
  });
  return outbox;
}

export function flushAcessosPendentes(): void {
  try {
    clearTimeout(retry);
    const queue = pendingAccesses();
    void queue.flush().finally(() => {
      clearTimeout(retry);
      if (queue.pending) retry = setTimeout(flushAcessosPendentes, 15000);
    });
  } catch { /* Tracking must never interrupt the public app. */ }
}

export function registrarAcesso(evento: string, recurso: string, dados: Record<string, unknown> = {}): void {
  try {
    pendingAccesses().enqueue({ evento_id: eventId(), tenant: APP_CONFIG.tenantSlug,
      visitante_id: getVisitanteId(), evento, recurso,
      dispositivo: typeof dados.plataforma === 'string' ? dados.plataforma : 'web',
      dados: { ...dados, ocorrido_em: new Date().toISOString() },
    });
    flushAcessosPendentes();
  } catch { /* Preserve navigation, share activation and clipboard access. */ }
}

export async function fetchPalavra(signal?: AbortSignal): Promise<Palavra> {
  const response = await fetch(`${APP_CONFIG.apiBaseUrl}/api/mobile/v1/palavra-do-dia/?tenant=${encodeURIComponent(APP_CONFIG.tenantSlug)}`, { signal, cache: 'no-store' });
  if (!response.ok) throw new Error('Não foi possível carregar a Palavra do Dia.');
  return response.json();
}

export type PeriodoVoluntarios = 'semana' | 'mes';
export type RegistroVoluntario = { data: string; hora: string; voluntario: string; local: string };
type VoluntariosPayload = { registros: RegistroVoluntario[]; proxima_pagina: number | null };

export async function fetchVoluntarios(periodo: PeriodoVoluntarios, signal?: AbortSignal): Promise<RegistroVoluntario[]> {
  const registros: RegistroVoluntario[] = [];
  let page: number | null = 1;
  while (page !== null) {
    const params = new URLSearchParams({ tenant: APP_CONFIG.tenantSlug, periodo, page: String(page) });
    const response = await fetch(`${APP_CONFIG.apiBaseUrl}/api/mobile/v1/voluntarios/?${params}`, { signal });
    if (!response.ok) throw new Error('Não foi possível carregar os voluntários.');
    const payload = await response.json() as VoluntariosPayload;
    if (!Array.isArray(payload.registros) || (payload.proxima_pagina !== null && (!Number.isInteger(payload.proxima_pagina) || payload.proxima_pagina <= page))) {
      throw new Error('Resposta inválida ao consultar voluntários.');
    }
    registros.push(...payload.registros);
    page = payload.proxima_pagina;
  }
  return registros;
}
