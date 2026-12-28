import React, {useEffect, useRef, useState} from 'react';
import {ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, TextInput, View} from 'react-native';
import {Ionicons} from '@expo/vector-icons';
import {APP_CONFIG, registrarAcesso} from '../services/api';
import {colors} from '../theme/theme';

type LessonSummary = {id:number; titulo:string; ordem:number; concluida:boolean};
type Module = {id:number; titulo:string; descricao:string; referencia:string; licoes:LessonSummary[]};
type Course = {id:number; titulo:string; descricao:string; modulos:Module[]; inscrito:boolean};
type Catalog = {csrf:string; igreja:string; aluno:{nome:string; usuario:string; telefone:string; telefone_pendente:boolean}|null; cursos:Course[]};
type Lesson = {id:number; titulo:string; ordem:number; concluida:boolean; conteudo:{referencias:string[]; texto_base?:string; paragrafos:string[]; reflexao:string[]; pratica:string; oracao?:string}; pergunta:{texto:string; opcoes:string[]}};
type Result = {correta:boolean; explicacao:string};

function Button({label,onPress,disabled=false,secondary=false}:{label:string;onPress:()=>void;disabled?:boolean;secondary?:boolean}) {
  return <Pressable accessibilityRole="button" disabled={disabled} onPress={onPress} style={[s.button,secondary&&s.secondary,disabled&&{opacity:0.5}]}><Text style={[s.buttonText,secondary&&{color:colors.navy}]}>{label}</Text></Pressable>;
}

export default function EscolaBiblica({onBack}:{onBack:()=>void}) {
  const [catalog,setCatalog]=useState<Catalog|null>(null);
  const [courseId,setCourseId]=useState<number|null>(null);
  const [moduleId,setModuleId]=useState<number|null>(null);
  const [lesson,setLesson]=useState<Lesson|null>(null);
  const [signup,setSignup]=useState(false);
  const [name,setName]=useState('');
  const [phone,setPhone]=useState('');
  const [user,setUser]=useState('');
  const [password,setPassword]=useState('');
  const [showPassword,setShowPassword]=useState(false);
  const [busy,setBusy]=useState(false);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState('');
  const [answer,setAnswer]=useState<number|null>(null);
  const [result,setResult]=useState<Result|null>(null);
  const scroll=useRef<ScrollView>(null);
  const csrf=useRef('');
  const course=catalog?.cursos.find(c=>c.id===courseId);
  const module=course?.modulos.find(m=>m.id===moduleId);
  const moduleNumber=course&&module?course.modulos.findIndex(m=>m.id===module.id)+1:1;

  async function request(path:string,body?:Record<string,unknown>) {
    const controller=new AbortController();
    const timeout=setTimeout(()=>controller.abort(),15000);
    try {
      const response=await fetch(`${APP_CONFIG.apiBaseUrl}/api/mobile/v1/escola/${path}${path.includes('?')?'&':'?'}tenant=${encodeURIComponent(APP_CONFIG.tenantSlug)}`,{
        method:body?'POST':'GET',credentials:'include',cache:'no-store',signal:controller.signal,
        headers:body?{'Content-Type':'application/json','X-CSRFToken':csrf.current}:undefined,
        body:body?JSON.stringify(body):undefined,
      });
      const payload=await response.json().catch(()=>({detail:'Não foi possível concluir. Atualize a página e tente novamente.'}));
      if(!response.ok)throw new Error(payload.detail||'Não foi possível concluir.');
      return payload;
    } catch(e) {
      if(e instanceof Error&&e.name==='AbortError')throw new Error('A conexão demorou. Tente novamente.');
      throw e;
    } finally {clearTimeout(timeout);}
  }
  async function refresh() {
    const data:Catalog=await request('catalogo/');
    csrf.current=data.csrf;
    setCatalog(data);
    return data;
  }
  function message(e:unknown) {setError(e instanceof Error?e.message:'Não foi possível conectar. Tente novamente.');}
  useEffect(()=>{refresh().catch(message).finally(()=>setLoading(false));},[]);
  useEffect(()=>{scroll.current?.scrollTo({y:0,animated:false});},[courseId,moduleId,lesson?.id]);
  async function action(work:()=>Promise<void>) {
    if(busy)return;
    setBusy(true);setError('');
    try {await work();} catch(e) {message(e);} finally {setBusy(false);}
  }
  function back() {
    setError('');setResult(null);setAnswer(null);
    if(lesson)setLesson(null);
    else if(moduleId)setModuleId(null);
    else if(courseId)setCourseId(null);
    else onBack();
  }
  async function openLesson(id:number) {
    await action(async()=>{
      const data:Lesson=await request(`licao/?id=${id}`);
      setLesson(data);setAnswer(null);setResult(null);
      registrarAcesso('recurso_acessado','Escola Bíblica',{acao:'licao_aberta',licao_id:id});
    });
  }
  const summaries=course?.modulos.flatMap(m=>m.licoes)||[];
  const total=summaries.length;
  const completed=summaries.filter(l=>l.concluida).length;
  const percentage=total?Math.round(completed/total*100):0;
  const next=module?.licoes.find(l=>lesson&&l.ordem>lesson.ordem);

  return <View style={s.screen}>
    <View style={s.header}><Pressable accessibilityRole="button" accessibilityLabel="Voltar" onPress={back} disabled={busy}><Ionicons name="chevron-back" size={25} color={colors.navy}/></Pressable><Text style={s.headerTitle}>Escola Bíblica</Text>{busy&&<ActivityIndicator color={colors.navy}/>}</View>
    <ScrollView ref={scroll} contentContainerStyle={s.content} keyboardShouldPersistTaps="handled">
      {error?<View accessibilityRole="alert" style={s.error}><Text style={s.errorText}>{error}</Text></View>:null}
      {loading?<ActivityIndicator color={colors.navy} style={{marginTop:40}}/>:!catalog?<Button label="Tentar novamente" onPress={()=>action(async()=>{await refresh();})}/>:<>
        {!catalog.aluno?<>
          <View style={s.hero}><Ionicons name="school-outline" size={30} color={colors.gold}/><Text style={s.eyebrow}>APRENDA NO SEU RITMO</Text><Text style={s.heroTitle}>A Palavra de Deus transformando vidas</Text><Text style={s.heroBody}>Cursos com estudos curtos, reflexão e atividades para colocar a fé em prática.</Text></View>
          <Text style={s.title}>{signup?'Crie sua conta de aluno':'Entre para começar'}</Text>
          <Text style={s.body}>Sua conta e seu progresso ficam vinculados a {catalog.igreja}.</Text>
          {signup&&<><Text style={s.label}>Seu nome</Text><TextInput accessibilityLabel="Seu nome" style={s.input} value={name} onChangeText={setName} maxLength={150} autoComplete="name" placeholder="Como podemos chamar você?"/></>}
          {signup&&<><Text style={s.label}>Telefone de contato (obrigatório)</Text><TextInput accessibilityLabel="Telefone de contato" aria-required={true} style={s.input} value={phone} onChangeText={setPhone} maxLength={40} keyboardType="phone-pad" autoComplete="tel" placeholder="(81) 99999-9999"/><Text style={s.hint}>Informe DDD e número. Sua igreja poderá usar este contato para acompanhar seus estudos.</Text></>}
          <Text style={s.label}>Usuário</Text><TextInput accessibilityLabel="Usuário" style={s.input} value={user} onChangeText={setUser} autoCapitalize="none" autoCorrect={false} maxLength={40} autoComplete="username" placeholder="Exemplo: maria.silva"/>
          <Text style={s.label}>Senha</Text><TextInput accessibilityLabel="Senha" style={s.input} value={password} onChangeText={setPassword} secureTextEntry={!showPassword} autoCapitalize="none" autoCorrect={false} maxLength={128} autoComplete={signup?'new-password':'current-password'} placeholder={signup?'Pelo menos 6 caracteres':'Digite sua senha'}/>
          <Pressable accessibilityRole="button" accessibilityLabel={showPassword?'Ocultar senha':'Mostrar senha'} onPress={()=>setShowPassword(!showPassword)} style={{alignSelf:'flex-start',flexDirection:'row',alignItems:'center',gap:7,paddingVertical:12}}><Ionicons name={showPassword?'eye-off-outline':'eye-outline'} size={20} color={colors.navy}/><Text style={s.link}>{showPassword?'Ocultar senha':'Mostrar senha'}</Text></Pressable>
          {signup&&<Text style={s.hint}>A senha pode ter somente números. Use pelo menos 6 caracteres.</Text>}
          {signup&&<Text style={s.hint}>Use letras sem acentos e números no usuário. Guarde seu usuário e sua senha para continuar os estudos depois.</Text>}
          <Button disabled={busy||!user||!password||(signup&&(!name||!phone.trim()||password.length<6))} label={signup?'Criar conta e começar':'Entrar'} onPress={()=>action(async()=>{
            await request('autenticar/',{acao:signup?'cadastrar':'entrar',nome:name,telefone:phone,usuario:user,senha:password});
            setPassword('');setShowPassword(false);setPhone('');await refresh();
          })}/>
          <Button secondary disabled={busy} label={signup?'Já tenho conta':'Quero me cadastrar'} onPress={()=>{setSignup(!signup);setError('');setPassword('');setShowPassword(false);}}/>
          <Text style={s.section}>CURSOS DISPONÍVEIS</Text>
          {catalog.cursos.map(c=><View key={c.id} style={s.card}><Text style={s.cardTitle}>{c.titulo}</Text><Text style={s.body}>{c.descricao}</Text><Text style={s.hint}>{c.modulos.length} módulo disponível • Cadastre-se para estudar</Text></View>)}
        </>:<>
          <View style={s.studentRow}><Text style={s.greeting}>Olá, {catalog.aluno.nome}!</Text><Pressable accessibilityRole="button" disabled={busy} onPress={()=>action(async()=>{await request('sair/',{});setLesson(null);setModuleId(null);setCourseId(null);setPassword('');setShowPassword(false);await refresh();})}><Text style={s.link}>Sair da conta</Text></Pressable></View>
          {catalog.aluno.telefone_pendente?<>
            <Text style={s.title}>Complete seu telefone de contato</Text><Text style={s.body}>Para continuar seus estudos, informe um telefone com DDD. Seu progresso anterior está preservado.</Text>
            <Text style={s.label}>Telefone de contato (obrigatório)</Text><TextInput accessibilityLabel="Telefone de contato" aria-required={true} style={s.input} value={phone} onChangeText={setPhone} maxLength={40} keyboardType="phone-pad" autoComplete="tel" placeholder="(81) 99999-9999"/>
            <Text style={s.hint}>Sua igreja poderá usar este contato para acompanhar seus estudos.</Text>
            <Button disabled={busy||!phone.trim()} label="Salvar telefone e continuar" onPress={()=>action(async()=>{await request('perfil/',{telefone:phone});setPhone('');await refresh();})}/>
          </>:!course?<>
            <Text style={s.eyebrowDark}>SUA JORNADA DE APRENDIZADO</Text><Text style={s.title}>Escolha um curso</Text><Text style={s.body}>Um passo de cada vez, com a Bíblia aberta e o coração disposto a aprender.</Text>
            {catalog.cursos.map(c=>{
              const lessons=c.modulos.flatMap(m=>m.licoes);const done=lessons.filter(l=>l.concluida).length;
              return <View key={c.id} style={s.card}><Ionicons name="book-outline" size={28} color={colors.navy}/><Text style={s.cardTitle}>{c.titulo}</Text><Text style={s.body}>{c.descricao}</Text><Text style={s.hint}>{c.modulos.length} módulo • {lessons.length} lições • {done} concluídas{c.inscrito?' • Inscrito':''}</Text><Button disabled={busy} label={done?'Continuar curso':c.inscrito?'Abrir curso':'Conhecer o curso'} onPress={()=>setCourseId(c.id)}/></View>;
            })}
            {catalog.cursos.length===0&&<Text style={s.body}>Novos cursos serão disponibilizados em breve.</Text>}
          </>:<>
            {!lesson&&<><Text style={s.eyebrowDark}>RECONSTRUINDO VIDAS</Text><Text style={s.title}>{course.titulo}</Text><View accessibilityLabel={`${percentage}% do curso concluído`} style={s.progressTrack}><View style={[s.progressFill,{width:`${percentage}%`}]}/></View><Text style={s.hint}>{completed} de {total} lições concluídas • {percentage}%</Text></>}
            {!module?<>
              <Text style={s.section}>MÓDULOS DO CURSO</Text>
              {!course.inscrito?<View style={s.card}><Text style={s.body}>{course.descricao}</Text><Text style={s.hint}>Inscreva-se para acessar os módulos e salvar seu progresso neste curso.</Text><Button disabled={busy} label="Inscrever-se no curso" onPress={()=>action(async()=>{await request('inscrever/',{curso_id:course.id});await refresh();})}/></View>:course.modulos.map((m,i)=><View key={m.id} style={s.card}><Text style={s.eyebrowDark}>MÓDULO {i+1}</Text><Text style={s.cardTitle}>{m.titulo}</Text><Text style={s.reference}>{m.referencia}</Text><Text style={s.body}>{m.descricao}</Text><Button disabled={busy} label="Abrir módulo" onPress={()=>setModuleId(m.id)}/></View>)}
              {percentage===100&&<View style={s.success}><Text style={s.successTitle}>Parabéns pela sua dedicação!</Text><Text style={s.body}>Você concluiu todas as lições disponíveis deste curso. Continue colocando a Palavra em prática.</Text></View>}
            </>:!lesson?<>
              <Text style={s.section}>MÓDULO {moduleNumber}</Text><Text style={s.title}>{module.titulo}</Text><Text style={s.body}>{module.descricao}</Text>
              {module.licoes.map((l,i)=>{
                const locked=i>0&&!module.licoes[i-1].concluida;
                return <Pressable key={l.id} accessibilityRole="button" accessibilityLabel={`${l.ordem}. ${l.titulo}${locked?', conclua a anterior':''}`} disabled={locked||busy} onPress={()=>openLesson(l.id)} style={[s.lessonRow,locked&&{opacity:0.55}]}><Ionicons name={l.concluida?'checkmark-circle':locked?'lock-closed-outline':'play-circle-outline'} size={26} color={l.concluida?'#23794D':colors.navy}/><View style={{flex:1}}><Text style={s.lessonTitle}>{l.ordem}. {l.titulo}</Text><Text style={s.hint}>{l.concluida?'Concluída • Revisar':locked?'Conclua a lição anterior':'Leitura e atividade • Cerca de 5 minutos'}</Text></View></Pressable>;
              })}
              {module.licoes.every(l=>l.concluida)&&<View style={s.success}><Text style={s.successTitle}>Módulo concluído!</Text><Text style={s.body}>Você concluiu as {module.licoes.length} lições deste módulo. Volte às lições sempre que quiser.</Text></View>}
            </>:<>
              <Text style={s.eyebrowDark}>MÓDULO {moduleNumber} • LIÇÃO {lesson.ordem} DE {module.licoes.length}</Text><Text style={s.title}>{lesson.titulo}</Text><Text style={s.reference}>{lesson.conteudo.referencias.join(' • ')}</Text>
              {lesson.conteudo.texto_base&&<View style={s.quote}><Text style={s.quoteText}>“{lesson.conteudo.texto_base}”</Text><Text style={s.reference}>{lesson.conteudo.referencias[0]}</Text></View>}
              <Text style={s.section}>VAMOS APRENDER</Text>{lesson.conteudo.paragrafos.map((p,i)=><Text key={i} style={s.body}>{p}</Text>)}
              <View style={s.reflection}><Text style={s.cardTitle}>Olhe para o seu coração</Text><Text style={s.hint}>Reflita com calma. Estas perguntas são pessoais e não precisam ser respondidas no aplicativo.</Text>{lesson.conteudo.reflexao.map((p,i)=><Text key={i} style={s.reflectionText}>{i+1}. {p}</Text>)}</View>
              <Text style={s.section}>PARA PRATICAR HOJE</Text><Text style={s.body}>{lesson.conteudo.pratica}</Text>
              {lesson.conteudo.oracao&&<View style={s.quote}><Text style={s.cardTitle}>Uma oração</Text><Text style={s.body}>{lesson.conteudo.oracao}</Text></View>}
              <Text style={s.section}>CONFIRA O QUE APRENDEU</Text><Text style={s.question}>{lesson.pergunta.texto}</Text>
              {lesson.pergunta.opcoes.map((option,i)=><Pressable key={i} accessibilityRole="radio" accessibilityState={{checked:answer===i}} disabled={busy||result?.correta===true} onPress={()=>{setAnswer(i);setResult(null);}} style={[s.option,answer===i&&s.selected]}><Ionicons name={answer===i?'radio-button-on':'radio-button-off'} color={colors.navy} size={22}/><Text style={s.optionText}>{option}</Text></Pressable>)}
              {result&&<View accessibilityRole="alert" style={result.correta?s.success:s.reflection}><Text style={s.successTitle}>{result.correta?'Muito bem! Lição concluída.':'Vamos tentar mais uma vez?'}</Text><Text style={s.body}>{result.explicacao}</Text></View>}
              {!result?.correta?<Button disabled={busy||answer===null} label="Conferir resposta e concluir" onPress={()=>action(async()=>{const feedback:Result=await request('licao/',{id:lesson.id,resposta:answer});setResult(feedback);if(feedback.correta)await refresh();})}/>:<Button disabled={busy} label={next?'Próxima lição':'Concluir módulo e ver progresso'} onPress={()=>next?openLesson(next.id):setLesson(null)}/>}
              <Text style={s.hint}>Conteúdo adaptado do estudo “{module.titulo}”, Pr. Junior.</Text>
            </>}
          </>}
        </>}
      </>}
    </ScrollView>
  </View>;
}

const s=StyleSheet.create({
 screen:{flex:1,backgroundColor:colors.white},header:{flexDirection:'row',alignItems:'center',gap:12,padding:18,borderBottomWidth:1,borderBottomColor:colors.line},headerTitle:{fontSize:19,fontWeight:'800',color:colors.navy,flex:1},content:{padding:20,paddingBottom:115,width:'100%',maxWidth:760,alignSelf:'center'},
 hero:{padding:24,borderRadius:18,backgroundColor:colors.navy,marginBottom:22},eyebrow:{fontSize:10,letterSpacing:1.2,color:colors.gold,fontWeight:'800',marginTop:16},heroTitle:{fontSize:27,lineHeight:34,fontWeight:'900',color:colors.white,marginVertical:12},heroBody:{fontSize:15,lineHeight:23,color:'#DFEAF0'},title:{fontSize:25,lineHeight:32,fontWeight:'800',color:colors.navy,marginBottom:12,marginTop:8},body:{fontSize:15,lineHeight:24,color:colors.ink,marginBottom:15},label:{fontSize:13,fontWeight:'700',color:colors.ink,marginBottom:7,marginTop:10},input:{borderWidth:1,borderColor:'#B7C6D0',borderRadius:10,padding:14,fontSize:15,backgroundColor:colors.white,color:colors.ink},button:{backgroundColor:colors.navy,borderRadius:10,paddingVertical:15,paddingHorizontal:18,alignItems:'center',marginTop:12},buttonText:{fontWeight:'800',fontSize:14,color:colors.white,textAlign:'center'},secondary:{backgroundColor:colors.soft,borderWidth:1,borderColor:colors.line},hint:{fontSize:12,lineHeight:19,color:colors.muted,marginTop:7,marginBottom:8},section:{fontSize:11,fontWeight:'800',letterSpacing:1.2,color:colors.muted,marginTop:26,marginBottom:12},card:{borderWidth:1,borderColor:colors.line,borderRadius:16,padding:20,marginBottom:16,marginTop:8},cardTitle:{fontSize:20,lineHeight:27,fontWeight:'800',color:colors.navy,marginBottom:10,marginTop:8},studentRow:{flexDirection:'row',justifyContent:'space-between',alignItems:'center',gap:12,marginBottom:24},greeting:{fontSize:15,fontWeight:'700',color:colors.navy,flex:1},link:{fontSize:12,fontWeight:'700',color:colors.navy},eyebrowDark:{fontSize:10,fontWeight:'800',letterSpacing:1.2,color:colors.blue,marginBottom:5},reference:{fontSize:13,lineHeight:21,color:colors.blue,fontWeight:'700',marginBottom:15},progressTrack:{height:8,backgroundColor:colors.line,borderRadius:4,overflow:'hidden'},progressFill:{height:8,backgroundColor:colors.gold},lessonRow:{flexDirection:'row',gap:14,alignItems:'center',padding:17,borderWidth:1,borderColor:colors.line,borderRadius:12,marginBottom:12},lessonTitle:{fontSize:15,lineHeight:22,color:colors.navy,fontWeight:'700'},quote:{backgroundColor:colors.soft,borderLeftWidth:4,borderLeftColor:colors.gold,borderRadius:12,padding:20,marginVertical:16},quoteText:{fontSize:19,lineHeight:29,color:colors.navy,marginBottom:12},reflection:{backgroundColor:'#F1F6FA',borderRadius:12,padding:18,marginVertical:16},reflectionText:{fontSize:15,lineHeight:24,color:colors.ink,marginTop:12},question:{fontSize:17,lineHeight:25,fontWeight:'700',color:colors.navy,marginBottom:16},option:{flexDirection:'row',alignItems:'center',gap:12,borderWidth:1,borderColor:colors.line,borderRadius:10,padding:15,marginBottom:10},selected:{backgroundColor:'#EDF4F8',borderColor:colors.navy},optionText:{fontSize:15,lineHeight:23,color:colors.ink,flex:1},success:{backgroundColor:'#EDF8F1',borderRadius:12,padding:18,marginVertical:16},successTitle:{fontSize:17,lineHeight:24,fontWeight:'800',color:colors.navy,marginBottom:8},error:{backgroundColor:'#FFF0ED',padding:15,borderRadius:10,marginBottom:15},errorText:{color:'#943B27',fontSize:14,lineHeight:21},
});
