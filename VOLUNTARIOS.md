# Controle de Voluntários

## Instalação e permissões

No ambiente de desenvolvimento, execute `venv\Scripts\python.exe manage.py migrate`.
A migration nova é `voluntarios.0001_initial`. Ela cria a tabela, FK obrigatória
para a igreja existente e índice por igreja/data/hora. Não há migração de dados.

As permissões Django são `voluntarios.view_registrovoluntario`,
`voluntarios.add_registrovoluntario`, `voluntarios.change_registrovoluntario` e
`voluntarios.delete_registrovoluntario`. Após migrar, um administrador deve
atribuí-las aos usuários ou grupos administrativos no cadastro de usuários/grupos
do Django Admin. A permissão de visualização também permite exportação.
Superusuários ainda precisam de vínculo ativo e igreja válida na sessão.
Não se concede acesso automaticamente a todos os usuários existentes.

O model novo não é registrado no Django Admin: as operações usam exclusivamente
as views com isolamento da igreja. Nenhum seletor de igreja é exposto nos formulários.

## Validação no administrativo

1. Entre com um usuário vinculado a uma igreja, com as quatro permissões acima.
2. Abra **Voluntários → Controle de Voluntários** (`/voluntarios/`).
3. Cadastre data/hora, nome e local, escolhendo se o registro será publicado.
4. Consulte por datas, nome e local; edite e confirme a exclusão de um registro.
5. Com mais de 25 resultados, vá à segunda página e exporte: o XLSX contém todos
   os resultados filtrados da igreja, com datas/horas nativas e cabeçalho formatado.
6. Repita com outro usuário, vinculado somente à segunda igreja. IDs de registros
   da primeira igreja devem resultar em 404 nas rotas de edição/exclusão.

Rotas administrativas: `/voluntarios/`, `/voluntarios/novo/`,
`/voluntarios/<id>/editar/`, `/voluntarios/<id>/excluir/`, `/voluntarios/exportar/`.
Os filtros são `data_inicio`, `data_fim` (ISO AAAA-MM-DD), `voluntario`, `local`.
`page` afeta somente a listagem. Parâmetros de igreja enviados pelo cliente são
ignorados: a igreja vem da sessão, validada em `UsuarioIgreja` a cada requisição.

## API pública e aplicativo

`GET /api/mobile/v1/voluntarios/?tenant=<slug>&periodo=semana`

Parâmetros: `tenant` obrigatório, `periodo=semana|mes` (padrão semana), `page`
inteiro positivo (padrão 1). Outros parâmetros e parâmetros duplicados retornam 400.
O tenant precisa ter igreja ativa e `ConfiguracaoApp.ativo=True`.
Tenant ausente retorna 400; desconhecido/inativo retorna 404, sem fallback.
Semana vai de segunda a domingo; mês é o mês do calendário, no fuso ativo do Django
(`America/Sao_Paulo`). O modelo atual de igreja não possui fuso próprio.

A resposta contém `periodo`, `total`, `proxima_pagina` e `registros`, com os campos
`data`, `hora`, `voluntario` e `local`. São retornados apenas os publicados daquela
igreja. A paginação limita a resposta a 100 registros; o app busca todas as páginas.
Há limite de 120 consultas/minuto por IP no cache Django (429 + Retry-After).
Com o cache local padrão, esse limite é por processo; para coordenação entre
workers, configure um backend de cache compartilhado na infraestrutura.

A identificação pública reutiliza o slug já usado pelo aplicativo. Como nos outros
endpoints públicos, o slug não é uma credencial: qualquer pessoa pode consultar
conteúdo publicado de uma igreja conhecida. A consulta sempre permanece restrita
à igreja solicitada, e não permite acessar conteúdo não publicado nem efetuar escritas.

No app, abra **Mais → Voluntários**. A tela inicia em **Esta Semana**, permite
**Este Mês**, atualização por gesto/botão e ao retornar ao primeiro plano, com
carregamento, mensagem vazia e tratamento de erros. Reutiliza `APP_CONFIG.tenantSlug`.
Para validar: cadastre registros da semana e do mês, além de um não publicado,
e confira os dois períodos. O não publicado não deve aparecer.
Execute `npm run web` ou a rotina Expo já usada pelo projeto para visualizar o código
novo. Para disponibilizar em instalações existentes, gere/publique a nova versão do
app ou o build web pelo processo de publicação existente.

## Testes

```powershell
$env:ENVIRONMENT='development'
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py test
.\venv\Scripts\python.exe manage.py showmigrations
cd mobile-app
npm run typecheck
node --test tests/voluntarios.test.cjs
```

Os testes do módulo usam duas igrejas e usuários com vínculos separados, verificando
CRUD, filtros, permissões, CSRF, sessão forjada, IDs de outra igreja, exportação
com paginação, strings de fórmulas, API pública, publicações, calendário, fuso,
paginação e limite de consultas. Os testes do serviço mobile cobrem períodos,
identificação da igreja, páginas, ausência de registros e falhas.
