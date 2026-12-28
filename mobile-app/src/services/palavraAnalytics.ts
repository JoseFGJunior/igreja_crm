import { Palavra, registrarAcesso } from './api';

type PalavraEvent = 'palavra_dia_clique' | 'palavra_dia_whatsapp_clique' | 'palavra_dia_copiar_clique'
  | 'palavra_dia_copia_concluida' | 'palavra_dia_copia_erro' | 'palavra_dia_compartilhamento_retorno'
  | 'palavra_dia_compartilhamento_cancelado' | 'palavra_dia_compartilhamento_erro';

export function registrarEventoPalavra(event: PalavraEvent, word?: Palavra | null, context: Record<string, unknown> = {}) {
  registrarAcesso(event, 'Palavra do Dia', {
    ...(word?.data ? { data_palavra: word.data } : {}),
    ...(word?.ordem_ciclo ? { ordem_ciclo: word.ordem_ciclo } : {}),
    ...(word?.referencia_biblica ? { referencia: word.referencia_biblica } : {}),
    ...context,
  });
}
