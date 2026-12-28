import React, { useEffect, useState } from 'react';
import { ActivityIndicator, AppState, Linking, Platform, Pressable, Share, ScrollView, StyleSheet, Text, View } from 'react-native';
import { fetchPalavra, Palavra } from '../services/api';
import { colors, styles } from '../theme/theme';
import { Ionicons } from '@expo/vector-icons';
import * as Clipboard from 'expo-clipboard';
import { shareDailyMessage } from '../services/shareDailyMessage';
import { registrarEventoPalavra } from '../services/palavraAnalytics';

const themes: Record<string, string> = { MOTIVACAO: 'Motivação', ESPERANCA: 'Esperança', CONSOLO: 'Consolo' };

export function PalavraDiaria({ onBack }: { onBack: () => void }) {
  const [word, setWord] = useState<Palavra | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [shareError, setShareError] = useState('');
  const [copyStatus, setCopyStatus] = useState('');
  const [manualCopy, setManualCopy] = useState(false);

  async function shareWhatsApp() {
    if (!word?.compartilhamento?.whatsapp_url) return;
    setShareError('');
    registrarEventoPalavra('palavra_dia_whatsapp_clique', word, {plataforma: Platform.OS});
    try {
      const result = await shareDailyMessage(word.compartilhamento, {
        platform: Platform.OS,
        webShare: Platform.OS === 'web' && typeof navigator !== 'undefined' && typeof navigator.share === 'function'
          ? content => navigator.share(content) : undefined,
        nativeShare: content => Share.share(content),
        openUrl: url => Linking.openURL(url),
      });
      registrarEventoPalavra(result === 'cancelled' ? 'palavra_dia_compartilhamento_cancelado' : 'palavra_dia_compartilhamento_retorno', word, {plataforma: Platform.OS, modo: result});
    } catch {
      registrarEventoPalavra('palavra_dia_compartilhamento_erro', word, {plataforma: Platform.OS});
      setShareError('Não foi possível abrir o compartilhamento. Use Copiar mensagem para grupo e cole no WhatsApp.');
    }
  }

  async function copyMessage() {
    if (!word?.compartilhamento?.texto) return;
    registrarEventoPalavra('palavra_dia_copiar_clique', word, {plataforma: Platform.OS});
    setCopyStatus('');
    setShareError('');
    try {
      const copied = await Clipboard.setStringAsync(word.compartilhamento.texto);
      if (!copied) throw new Error('Clipboard unavailable');
      registrarEventoPalavra('palavra_dia_copia_concluida', word, {plataforma: Platform.OS});
      setManualCopy(false);
      setCopyStatus('Mensagem copiada. Abra o grupo no WhatsApp e cole.');
    } catch {
      registrarEventoPalavra('palavra_dia_copia_erro', word, {plataforma: Platform.OS});
      setManualCopy(true);
      setCopyStatus('Selecione o texto abaixo para copiar e cole no grupo do WhatsApp.');
    }
  }

  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let controller: AbortController | undefined;
    let requestId = 0;
    async function load() {
      const id = ++requestId;
      controller?.abort();
      controller = new AbortController();
      const request = controller;
      clearTimeout(timer);
      setLoading(true);
      const timeout = setTimeout(() => request.abort(), 12000);
      let delay = 60000;
      try {
        const value = await fetchPalavra(request.signal);
        if (!alive || id !== requestId) return;
        setWord(value);
        setCopyStatus('');
        setManualCopy(false);
        setShareError('');
        setError('');
        const next = value.proxima_atualizacao ? Date.parse(value.proxima_atualizacao) : NaN;
        if (Number.isFinite(next)) delay = Math.max(1000, next - Date.now() + 250);
      } catch {
        if (!alive || id !== requestId) return;
        setWord(null);
        setError('Não foi possível carregar a Palavra do Dia. Confira sua conexão e tente novamente.');
      } finally {
        clearTimeout(timeout);
        if (alive && id === requestId) {
          setLoading(false);
          timer = setTimeout(() => void load(), delay);
        }
      }
    }
    void load();
    const subscription = AppState.addEventListener('change', state => {
      if (state === 'active') void load();
    });
    return () => { alive = false; controller?.abort(); clearTimeout(timer); subscription.remove(); };
  }, [attempt]);

  const date = word?.data ? new Date(word.data + 'T12:00:00').toLocaleDateString('pt-BR') : '';
  return <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
    <View style={local.header}>
      <Pressable onPress={onBack} accessibilityLabel="Voltar ao início" style={local.back}><Text style={local.backText}>‹</Text></Pressable>
      <Text style={styles.headerTitle}>Palavra do Dia</Text>
    </View>
    {loading ? <View style={local.feedback}><ActivityIndicator color={colors.navy} /><Text style={local.body}>Carregando a palavra de hoje…</Text></View>
      : error ? <View style={local.feedback}><Text accessibilityRole="alert" style={local.body}>{error}</Text><Pressable style={styles.button} onPress={() => setAttempt(value => value + 1)}><Text style={styles.buttonText}>Tentar novamente</Text></Pressable></View>
      : word ? <>
        <Text style={styles.eyebrow}>{themes[word.tema || ''] || 'REFLEXÃO DIÁRIA'} · {date}</Text>
        <Text style={styles.title}>{word.titulo}</Text>
        <View style={local.scripture}>
          <Text style={local.verse}>“{word.texto_biblico}”</Text>
          <Text style={local.reference}>{word.referencia_biblica}</Text>
          {word.traducao ? <Text style={local.translation}>{word.traducao}</Text> : null}
        </View>
        {word.reflexao ? <><Text style={local.heading}>Para refletir</Text><Text style={local.body}>{word.reflexao}</Text></> : null}
        {word.aplicacao ? <><Text style={local.heading}>Para viver hoje</Text><Text style={local.body}>{word.aplicacao}</Text></> : null}
        {word.oracao ? <View style={local.prayer}><Text style={local.heading}>Uma oração</Text><Text style={local.body}>{word.oracao}</Text></View> : null}
        {word.compartilhamento ? <View style={local.shareArea}>
          <Pressable accessibilityRole="button" accessibilityLabel="Compartilhar Palavra do Dia no WhatsApp" style={local.whatsappButton} onPress={() => void shareWhatsApp()}>
            <Ionicons name="logo-whatsapp" size={22} color="#FFFFFF" />
            <Text style={local.whatsappText}>Compartilhar no WhatsApp</Text>
          </Pressable>
          <Pressable accessibilityRole="button" accessibilityLabel="Copiar mensagem para grupo" style={local.copyButton} onPress={() => void copyMessage()}>
            <Ionicons name="copy-outline" size={20} color={colors.navy} />
            <Text style={local.copyText}>Copiar mensagem para grupo</Text>
          </Pressable>
          <Text style={local.shareNote}>Na tela de compartilhamento, escolha WhatsApp e procure o grupo. Se o grupo não aparecer, copie a mensagem e cole diretamente nele.</Text>
          {copyStatus ? <Text accessibilityRole="alert" style={local.copyStatus}>{copyStatus}</Text> : null}
          {manualCopy ? <Text selectable style={local.copyPreview}>{word.compartilhamento.texto}</Text> : null}
          {shareError ? <Text accessibilityRole="alert" style={local.body}>{shareError}</Text> : null}
        </View> : null}
        {word.creditos ? <View style={local.credits}><Text style={local.creditText}>{word.creditos}</Text><Pressable onPress={() => void Linking.openURL('https://ebible.org/porbr2018/')} accessibilityRole="link"><Text style={local.link}>Fonte e tradução bíblica</Text></Pressable><Pressable onPress={() => void Linking.openURL('https://creativecommons.org/licenses/by/3.0/br/')} accessibilityRole="link"><Text style={local.link}>Licença de uso do texto bíblico</Text></Pressable></View> : null}
      </> : null}
  </ScrollView>;
}

const local = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', marginBottom: 24 },
  back: { paddingVertical: 4, paddingRight: 18 },
  backText: { color: colors.navy, fontSize: 38, lineHeight: 42 },
  scripture: { backgroundColor: '#EEF4F7', padding: 24, borderRadius: 18, marginVertical: 20, borderLeftWidth: 4, borderLeftColor: colors.navy },
  verse: { fontSize: 22, lineHeight: 34, color: colors.navy },
  reference: { marginTop: 16, fontWeight: '700', color: colors.navy, fontSize: 15 },
  translation: { marginTop: 5, color: colors.muted, fontSize: 12 },
  heading: { color: colors.navy, fontSize: 19, fontWeight: '700', marginBottom: 8, marginTop: 12 },
  body: { color: colors.ink, fontSize: 16, lineHeight: 27, marginBottom: 16 },
  prayer: { padding: 20, backgroundColor: '#F6F4EF', borderRadius: 16, marginTop: 12 },
  shareArea: { marginTop: 24 },
  whatsappButton: { flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: 10, backgroundColor: '#128C47', paddingVertical: 16, paddingHorizontal: 16, borderRadius: 12 },
  copyButton: { flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: 10, borderWidth: 1, borderColor: colors.line, paddingVertical: 14, paddingHorizontal: 12, borderRadius: 12, marginTop: 12 },
  copyText: { color: colors.navy, fontSize: 14, fontWeight: '700' },
  copyStatus: { color: colors.navy, fontSize: 14, lineHeight: 22, marginTop: 12 },
  copyPreview: { color: colors.ink, backgroundColor: '#F4F7F9', padding: 14, fontSize: 14, lineHeight: 23, marginTop: 12 },
  whatsappText: { color: '#FFFFFF', fontSize: 15, fontWeight: '700' },
  shareNote: { color: colors.muted, fontSize: 12, lineHeight: 18, marginTop: 10, textAlign: 'center' },
  credits: { marginTop: 28, borderTopWidth: 1, borderTopColor: '#E2E8EC', paddingTop: 16, paddingBottom: 20 },
  creditText: { color: colors.muted, fontSize: 11, lineHeight: 18 },
  link: { color: colors.navy, fontSize: 12, marginTop: 8, textDecorationLine: 'underline' },
  feedback: { paddingVertical: 40, gap: 18 },
});
