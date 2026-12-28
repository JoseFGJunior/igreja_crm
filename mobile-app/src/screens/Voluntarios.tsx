import React, { useEffect, useState } from 'react';
import { ActivityIndicator, AppState, Pressable, RefreshControl, ScrollView, Text, View } from 'react-native';
import { fetchVoluntarios, PeriodoVoluntarios, RegistroVoluntario } from '../services/api';
import { colors, styles } from '../theme/theme';

const DIAS = ['Domingo', 'Segunda-feira', 'Terça-feira', 'Quarta-feira', 'Quinta-feira', 'Sexta-feira', 'Sábado'];

export default function Voluntarios({ onBack }: { onBack: () => void }) {
  const [periodo, setPeriodo] = useState<PeriodoVoluntarios>('semana');
  const [registros, setRegistros] = useState<RegistroVoluntario[]>([]);
  const [loading, setLoading] = useState(true);
  const [erro, setErro] = useState('');
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    const subscription = AppState.addEventListener('change', state => {
      if (state === 'active') setRefresh(value => value + 1);
    });
    return () => subscription.remove();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setErro('');
    setRegistros([]);
    const timeout = setTimeout(() => controller.abort(), 15000);
    fetchVoluntarios(periodo, controller.signal)
      .then(items => { if (active) setRegistros(items); })
      .catch(() => { if (active) setErro('Não foi possível carregar os voluntários. Verifique sua conexão e tente novamente.'); })
      .finally(() => { clearTimeout(timeout); if (active) setLoading(false); });
    return () => { active = false; clearTimeout(timeout); controller.abort(); };
  }, [periodo, refresh]);

  return <View style={styles.screen}>
    <View style={styles.header}>
      <Pressable accessibilityLabel="Voltar" onPress={onBack} style={{ marginRight: 14 }}><Text style={{ color: colors.navy }}>‹ Voltar</Text></Pressable>
      <Text style={styles.headerTitle}>Escala de Voluntários</Text>
    </View>
    <View style={{ flexDirection: 'row', gap: 10, padding: 16 }}>
      {(['semana', 'mes'] as const).map(item => <Pressable key={item} accessibilityRole="button" accessibilityState={{ selected: periodo === item }} onPress={() => setPeriodo(item)} style={{ flex: 1, padding: 12, borderRadius: 12, backgroundColor: periodo === item ? colors.navy : colors.soft }}>
        <Text style={{ textAlign: 'center', fontWeight: '700', color: periodo === item ? colors.white : colors.ink }}>{item === 'semana' ? 'Esta Semana' : 'Este Mês'}</Text>
      </Pressable>)}
    </View>
    <ScrollView contentContainerStyle={styles.content} refreshControl={<RefreshControl refreshing={loading} onRefresh={() => setRefresh(value => value + 1)} />}>
      {loading && <ActivityIndicator accessibilityLabel="Carregando voluntários" color={colors.navy} />}
      {!!erro && <Text accessibilityRole="alert" style={{ color: colors.ink, marginBottom: 16 }}>{erro}</Text>}
      {!loading && !erro && registros.length === 0 && <Text style={{ color: colors.muted }}>Nenhum voluntário publicado neste período.</Text>}
      {registros.map((registro, index) => {
        // Parse a calendar date at local noon, avoiding UTC shifting to the previous day.
        const [ano, mes, dia] = registro.data.split('-').map(Number);
        const data = new Date(ano, mes - 1, dia, 12);
        return <View key={`${registro.data}-${registro.hora}-${index}`} style={{ padding: 16, marginBottom: 12, borderRadius: 12, backgroundColor: colors.soft }}>
          <Text style={{ fontWeight: '800', color: colors.navy, marginBottom: 8 }}>{DIAS[data.getDay()]} — {registro.data.split('-').reverse().join('/')}</Text>
          <Text style={{ color: colors.ink }}>Horário: {registro.hora}</Text>
          <Text style={{ color: colors.ink }}>Voluntário: {registro.voluntario}</Text>
          <Text style={{ color: colors.ink }}>Local: {registro.local}</Text>
        </View>;
      })}
      <Pressable accessibilityRole="button" onPress={() => setRefresh(value => value + 1)} style={styles.button}><Text style={styles.buttonText}>{erro ? 'Tentar novamente' : 'Atualizar'}</Text></Pressable>
    </ScrollView>
  </View>;
}
