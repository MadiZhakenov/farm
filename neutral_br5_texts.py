"""BR «жиза», партия 5 (айди 10001, +100): новые нейтральные текстволлы на португальском, без продукта и брендов.
Формат как neutral_br4_texts: S(title, text, desc, tag, tags, g). g="f" — женский род (только девушки). Списки — плашками."""

from __future__ import annotations

from neutral_br3_texts import _DUR, S

STORIES = [
    S("Conferir se tranquei a porta 🚪", "saí de casa.\ndescí 3 andares.\nvolto pra conferir\nse tranquei a porta.\ntranquei.\nsempre tranco.\nmas volto mesmo assim 🙂", "Todo dia, sem falta 👇", "#rotina", "porta, trancar, rotina, ansiedade"),
    S("Fone de ouvido embolado no bolso 🎧", "guardei o fone\nno bolso\nbem direitinho.\n10 minutos depois:\num nó\nque nem a NASA resolve 😭", "Como isso acontece?? 👇", "#fone", "fone de ouvido, nó, bolso, vida real"),
    S("Descongelar a carne de última hora 🥩", "\"vou fazer carne hoje.\"\n18h: carne congelada.\n18h05: carne na água.\n18h30: pizza.\nsempre pizza 🍕", "Plano B sempre existe 👇", "#janta", "janta, carne, pizza, planejamento"),
    S("Ar-condicionado: 23 ou 24? ❄️", "ninguém:\neu:\n\"coloca 23.\"\n\"tá frio, 24.\"\n\"tá quente, 23.\"\nessa guerra\nnunca vai acabar 😤", "Time 23 ou time 24? 👇", "#arcondicionado", "ar condicionado, temperatura, casa, discussão"),
    S("Ver o horário e não registrar ⏰", "olho o relógio:\n\"14h20.\"\n5 segundos depois:\n\"que horas são?\"\nolho de novo.\nnão registrei nada 💀", "Cérebro desligado 👇", "#cerebro", "relógio, hora, distração, cérebro"),
    S("Mochila nova, 3 dias depois 🎒", "mochila nova:\norganizada, bonita.\n3 dias depois:\n7 papéis amassados,\n1 carregador,\n1 bala derretida\ne um pedaço de nada 🥲", "Toda mochila vira isso 👇", "#mochila", "mochila, bagunça, papéis, rotina"),
    S("Dizer \"vamos marcar\" e nunca marcar 📅", "\"vamos marcar!\"\n\"bora, com certeza!\"\n\"me chama!\"\n\n(nunca marcamos.\nnós dois sabemos.\nmas foi bonito falar) 🙂", "Quem tem esse amigo? 👇", "#amizade", "marcar, amigos, desculpa, convite"),
    S("A tampa que nunca fecha direito 🫙", "fecho o pote.\nvirou de ponta-cabeça.\nescorreu tudo.\nnão fechei direito.\nde novo.\nA tampa ganhou 😭", "Todo dia uma batalha 👇", "#cozinha", "tampa, pote, cozinha, bagunça", "f"),
    S("Mensagem de áudio de 4 minutos 🎙️", "recebi um áudio\nde 4 minutos.\nouvi em 2x.\nresumo:\n\"tava só lembrando\nde você.\"\nperdi 2 minutos da vida 🙂", "Manda texto, por favor 👇", "#audio", "áudio, mensagem, whatsapp, amizade"),
    S("Dormir cedo e acordar às 3h 🌙", "\"hoje vou dormir cedo.\"\n22h: cama.\n3h: acordei.\n3h05: pensando\nem algo que falei\nem 2014 😭", "A mente não perdoa 👇", "#madrugada", "dormir, madrugada, ansiedade, pensamentos"),
    S("O ventilador de teto que balança 🌀", "ligo o ventilador\nde teto.\nele balança.\neu olho.\nele balança mais.\nreza pra ele\nnão cair\nenquanto eu durmo 🙏", "Todo verão a mesma fé 👇", "#verao", "ventilador, teto, calor, medo"),
    S("Arrumar o quarto e perder tudo 🧹", "arrumei o quarto.\nagora não acho\nnada.\nonde tá meu carregador?\nonde tá minha blusa?\nantes era bagunça\ne eu achava tudo 😭", "A bagunça tem lógica 👇", "#arrumacao", "arrumar quarto, bagunça, achar coisas, rotina", "f"),
    S("Esquecer o que ia fazer ao entrar no quarto 🚶", "entro no quarto.\nparo.\nolho em volta.\n\"o que eu vim fazer aqui?\"\nvolto pra sala.\naí lembro.\nvolto pro quarto.\nesqueço 💀", "Corredor de pegadinha 👇", "#memoria", "esquecer, quarto, memória, rotina"),
    S("Pedir só uma batata frita 🍟", "\"posso pegar\numa batatinha?\"\n(5 minutos)\n\"acabou?\"\n\"você comeu tudo.\"\n\"só peguei\numa por vez.\" 😇", "Matemática da batata 👇", "#batata", "batata frita, dividir, comida, humor"),
    S("Contar quantos dias faltam pro fim de semana 📆", "segunda:\n\"faltam 5 dias.\"\nterça:\n\"faltam 4.\"\nquarta:\n\"metade!\"\nquinta:\n\"quase.\"\nsexta: 17h59\n18h: acabou o ânimo 😭", "A semana mais longa 👇", "#semana", "semana, sexta, trabalho, ansiedade"),
    S("Abrir a geladeira de novo, sem fome 🧊", "abro a geladeira.\nolho.\nfecho.\n2 minutos depois:\nabro de novo.\nnada mudou.\nmas vai que aparece\nalgo novo 🥲", "Vai que apareceu né 👇", "#geladeira", "geladeira, fome, rotina, comida"),
    S("A bateria que cai de 20% pra 1% 🪫", "celular: 20%.\neu: \"dá pra aguentar.\"\ncelular: 1%.\neu: \"como assim??\"\ncelular: desliga.\neu: \"eu avisei.\"\n(ninguém avisou) 😭", "Mentira, ninguém avisou 👇", "#celular", "bateria, celular, carregar, tecnologia"),
    S("Fingir que entendi a piada 😅", "todo mundo ri.\neu rio.\nninguém explica.\nme pergunto:\n\"qual era a piada?\"\nrio de novo\npra garantir 🙂", "Todo mundo já fez 👇", "#social", "piada, rir, fingir, grupo"),
    S("Ligar o chuveiro e esquecer a toalha 🛁", "entro no banho.\ntudo pronto.\nsabonete, shampoo.\n\"cadê a toalha?\"\nsaio pingando\npelo corredor\ncom a dignidade no chão 💀", "O clássico de todo banho 👇", "#banho", "toalha, banho, esquecer, casa"),
    S("Esperar a pessoa terminar de digitar ✍️", "\"digitando...\"\n\"digitando...\"\n\"digitando...\"\n(mensagem recebida):\n\"ok\" 😐", "5 minutos pra isso 👇", "#digitando", "digitando, mensagem, whatsapp, ok"),
    S("Chegar cedo e esperar no carro 🚗", "cheguei 20 minutos\nantes.\nnão vou entrar ainda.\nfico no carro,\nolhando o celular,\nfingindo que\nestou ocupada 🙂", "Quem mais faz isso? 👇", "#chegarcedo", "chegar cedo, carro, espera, ansiedade", "f"),
    S("Procurar o óculos que está na cabeça 👓", "\"cadê meu óculos?\"\nprocuro em casa toda.\n\"alguém viu?\"\n\"tá na sua cabeça.\"\n🙂 obrigado, eu já sabia 😭", "Aconteceu comigo ontem 👇", "#oculos", "óculos, procurar, esquecer, família"),
    S("Conversa de elevador 🛗", "elevador.\n\"oi.\"\n\"oi.\"\n\"calor, né?\"\n\"nossa, muito.\"\n(silêncio por 12 andares)\n\"tchau.\"\n\"tchau.\"\nnunca mais nos vimos 🙂", "O melhor papo do prédio 👇", "#elevador", "elevador, vizinho, papo, silêncio"),
    S("Salvar post pra ver depois 📌", "salvei 400 receitas.\nfiz 0.\nsalvei 200 treinos.\nfiz 0.\nsalvei 80 viagens.\nfui pra 0.\nmas tá tudo salvo 🙂", "Salvar já conta, né? 👇", "#salvar", "salvar, receitas, treinos, rede social"),
    S("Mudar de playlist 7 vezes 🎶", "\"vou ouvir música.\"\nabro a playlist:\nnão tô no clima.\nabro outra: nada.\nabro outra: nada.\n20 minutos depois:\nsilêncio 😭", "Nenhuma playlist serve 👇", "#playlist", "playlist, música, escolher, tédio"),
    S("Mandar mensagem e olhar o celular 10x 📱", "mandei uma mensagem.\nolho o celular.\nnada.\nvolto a trabalhar.\nolho de novo.\nnada.\nvisualizou.\nnão respondeu 🥲", "A espera dói 👇", "#mensagem", "mensagem, visualizou, esperar, ansiedade", "f"),
    S("Comer na cama e o farelo 🍞", "\"vou comer na cama,\ntô com cuidado.\"\n10 minutos depois:\nfarelo\nem tudo.\nde manhã\nacordo com o pão\nnas costas 😭", "Quem nunca? 👇", "#cama", "comer na cama, farelo, pão, bagunça"),
    S("Dizer \"já estou chegando\" 🚿", "\"já tô chegando!\"\n(saindo do chuveiro)\n\"tô quase aí!\"\n(procurando a chave)\n\"cheguei!\"\n(ainda em casa)\n\"tô na porta.\"\n(na porta de casa) 😇", "A arte de atrasar 👇", "#atraso", "chegando, atrasar, desculpa, amigos"),
    S("O app de delivery que demora demais 🛵", "pedi \"30–40 min\".\n50 minutos:\n\"preparando.\"\n70 minutos:\n\"a caminho.\"\n90 minutos:\ncomi cereal.\n100 minutos:\nchegou. com fome nenhuma 😭", "Sempre assim 👇", "#delivery", "delivery, comida, demora, fome"),
    S("Esperar o micro-ondas chegar no 1 ⏲️", "30 segundos.\nfico olhando\no micro-ondas.\n3, 2, 1...\nabro antes do bip\npra não fazer barulho.\nninguém tá dormindo.\nmas faço mesmo assim 🙂", "Todo mundo faz 👇", "#microondas", "micro-ondas, bip, cozinha, hábito"),
    S("Sentar e levantar 5 vezes 🪑", "sento.\nlembro do copo d'água.\nlevanto.\nbebo.\nsento.\nlembro do carregador.\nlevanto.\nsento.\nlembro da janela.\nlevanto 😭", "Ninguém consegue ficar sentado 👇", "#rotina", "levantar, sentar, esquecer, trabalho"),
    S("A conta que chega e ninguém quer abrir 💸", "recebi a conta de luz.\nolhei o envelope.\ndeixei na mesa.\n3 dias depois\nainda tá lá.\nfechado.\ncomo se não existisse 🙂", "Se eu não abrir, não existe 👇", "#contas", "conta de luz, boleto, dinheiro, adulto"),
    S("Esquecer o nome da pessoa na hora de apresentar 😬", "\"gente, essa é a...\"\n(branco total)\n\"...minha amiga!\"\na amiga:\n\"nos conhecemos\nhá 5 anos.\" 💀", "Vergonha eterna 👇", "#vergonha", "esquecer nome, vergonha, amiga, apresentação", "f"),
    S("A fila que anda mais devagar quando eu entro 🛒", "troco de fila.\na fila anterior\nanda.\na minha\nparou.\nvolto pra primeira.\nparou também.\nsou o azar da fila 😭", "A fila me escolhe 👇", "#fila", "fila, mercado, azar, paciência"),
    S("Comer escondido pra não dividir 🍫", "\"alguém quer chocolate?\"\n\"eu não.\"\n(esconde o pacote)\n\"tá comendo o quê?\"\n\"nada.\"\n(mastigando)\nacabou o chocolate 😇", "O segredo é o silêncio 👇", "#chocolate", "chocolate, esconder, dividir, humor"),
    S("Sair pra comprar uma coisa e voltar com cinco 🛍️", "\"vou só comprar pão.\"\nvolto com:\npão, sorvete,\n3 cremes, 1 vela,\numa meia\ne nenhum pão 😭", "Quem nunca? 👇", "#compras", "mercado, compras, pão, impulso"),
    S("Quando o vizinho liga a furadeira às 8h 🔨", "sábado, 8h.\nfuradeira.\n8h10: furadeira.\n8h30: martelo.\n9h: música alta.\no vizinho\ntem mais energia\nque eu em um mês 😭", "Todo fim de semana 👇", "#vizinho", "vizinho, furadeira, sábado, barulho"),
    S("Dormir com o celular na mão 📲", "\"só mais 5 minutos.\"\n1h depois:\nainda rolando.\ntela cai no rosto.\neu me assusto.\nlargo.\npego de novo 😭", "Todo dia, a mesma cena 👇", "#celular", "dormir, celular, rolar tela, vício"),
    S("Falar \"depois eu vejo\" e nunca ver ⏳", "\"depois eu vejo.\"\n\"já viu?\"\n\"ainda não.\"\n\"já viu?\"\n\"quase.\"\n3 meses depois:\n\"ah, vi sim.\"\n(não vi) 🙂", "Mentira com carinho 👇", "#depois", "depois eu vejo, desculpa, mentira, amigos"),
    S("A caixa de remédio que tem de tudo 💊", "gaveta de remédios:\n3 de dor de cabeça,\n2 de febre,\n1 vencido de 2019.\nnenhum que eu precise\nagora 🥲", "Toda casa tem essa gaveta 👇", "#remedios", "remédios, gaveta, casa, vida real"),
    S("Escolher o que assistir por 1 hora 📺", "abro o streaming.\nrolo 30 minutos.\n\"nada interessante.\"\nvolto pro começo.\nrolo mais.\nacabo vendo\num filme que já vi 😭", "Nada de novo, só o antigo 👇", "#filme", "streaming, filme, escolher, indecisão"),
    S("Rir sozinha lembrando de algo 😂", "estou no ônibus.\nlembro de uma\ncoisa engraçada\nde 2017.\nrio alto.\ntodo mundo olha.\ndisfarço com tosse 🙂", "Quem nunca? 👇", "#risada", "rir sozinha, ônibus, lembrança, vergonha", "f"),
    S("Ficar com pena de matar o inseto 🐜", "tem uma formiga\nna mesa.\nvou matar?\nnão.\nela tem família.\nolho pra ela\n5 minutos.\nela vai embora.\nnos despedimos 😌", "Sou o amigo das formigas 👇", "#formiga", "formiga, inseto, casa, pena"),
    S("O som do alarme que eu mesma coloquei ⏰", "alarme às 6h:\n\"eu vou levantar.\"\n6h10: soneca.\n6h20: soneca.\n6h40: pulo da cama.\nculpa o alarme\nque eu coloquei 😭", "Culpa da eu de ontem 👇", "#alarme", "alarme, soneca, acordar, manhã", "f"),
    S("Ver a lua e achar bonita 🌙", "saí pra jogar o lixo.\nolhei pro céu.\na lua tava linda.\nfiquei 5 minutos\nolhando.\no lixo\nficou na mão 🙂", "Momentos pequenos 👇", "#lua", "lua, céu, lixo, calma"),
    S("A roupa que cabia, ontem 👖", "provo a calça.\n\"nossa, apertou.\"\n\"lavou e encolheu.\"\nsó pode ser\na calça.\nnão foi o pão de queijo 😇", "A calça encolhe 👇", "#calca", "calça, encolher, roupa, humor"),
    S("Procurar o controle remoto 📺", "\"cadê o controle?\"\ndebaixo da almofada.\nno sofá.\nna mesa.\nno banheiro?\nachei:\nna geladeira.\nninguém sabe como 💀", "Mistério da casa 👇", "#controle", "controle remoto, procurar, casa, mistério"),
    S("Esquecer a senha do wi-fi 📶", "\"qual é a senha\ndo wi-fi?\"\n\"tá no roteador.\"\n\"cadê o roteador?\"\n\"atrás da TV.\"\nlevanto o móvel\npra ler 8 letras 😭", "Sempre atrás do móvel 👇", "#wifi", "senha, wifi, roteador, internet"),
    S("A planta que morre mesmo regando 🪴", "regou todo dia.\nmurchou.\ndeixou de regar.\nmurchou.\nperguntei pra planta:\n\"o que você quer?\"\nela não respondeu 🥀", "Planta é difícil 👇", "#planta", "planta, regar, morrer, casa", "f"),
    S("A louça que nunca acaba 🍽️", "lavo a louça.\nacabou.\n10 minutos depois:\num copo na pia.\num prato.\num garfo.\na louça\nse reproduz sozinha 😭", "Louça: o ciclo infinito 👇", "#louca", "louça, pia, cozinha, rotina"),
    S("Falar \"já vou\" e ficar mais 1 hora 🛋️", "\"já vou dormir.\"\n(1h depois)\n\"só mais um\nepisódio.\"\n(2h depois)\n\"amanhã me arrependo.\"\n(amanhã me arrependi) 😭", "Mais um episódio 👇", "#serie", "série, episódio, dormir tarde, vício"),
    S("O abraço de despedida que não acaba 🤗", "\"tchau, até logo!\"\nabraço.\n\"ah, esqueci de falar...\"\n10 minutos de conversa\nna porta.\n\"agora tchau mesmo!\"\nmais 5 minutos 🙂", "Despedida brasileira 👇", "#despedida", "despedida, abraço, conversa, família"),
    S("Perder o ônibus por 5 segundos 🚌", "chego no ponto\ncorrendo.\no ônibus\nfecha a porta\nna minha cara.\nele olha.\neu olho.\nele vai embora\nsem culpa 😭", "Sempre por 5 segundos 👇", "#onibus", "ônibus, atrasar, ponto, correr"),
    S("Perguntar \"tá tudo bem?\" e responder \"tá\" 🙂", "\"tá tudo bem?\"\n\"tá.\"\n(não tá)\n\"mesmo?\"\n\"mesmo.\"\n(2 dias de pensamento)\n\"na verdade...\" 🥲", "Tá tudo bem, né? 👇", "#vida", "tudo bem, conversa, desabafo, amizade", "f"),
    S("Achar dinheiro no bolso do casaco 💵", "lavei o casaco.\nbolso do inverno passado:\n20 reais.\nsintomas:\nfeliz como quem\nganhou na loteria 🥹", "Melhor sensação 👇", "#dinheiro", "dinheiro, casaco, bolso, surpresa"),
    S("Conversar com a TV desligada 📺", "TV desligada.\nvejo meu reflexo.\n\"quem é essa pessoa?\"\n\"sou eu.\"\n\"tô com cara\nde cansada.\"\nligo a TV\npra me distrair 😅", "O reflexo não perdoa 👇", "#reflexo", "TV, reflexo, cansaço, rotina", "f"),
    S("Quando alguém lê sua mensagem em voz alta 😳", "\"olha o que ela\nmandou: ...\"\nlê tudo\nem voz alta,\ncom a voz de dramático.\ne eu rindo\nde vergonha 💀", "A voz muda tudo 👇", "#vergonha", "mensagem, voz alta, vergonha, amigos"),
    S("Limpar a casa só quando alguém avisa que vem 🧼", "\"vou aí em 10 minutos!\"\nlimpo a casa toda.\n\"cheguei!\"\nabro a porta:\n\"nossa, sempre assim,\nlimpinha!\"\nsemana inteira de bagunça 😇", "A visita mágica 👇", "#visita", "limpar, visita, bagunça, casa"),
    S("Esperar a água ferver 🫖", "olho a panela.\nnão ferve.\nvou fazer outra coisa.\nvolta:\ntransbordou.\npanela suja.\npaciência: zero 😭", "Panela observada não ferve 👇", "#panela", "água, ferver, panela, cozinha"),
    S("Abrir a janela e ver o dia 🌤️", "abri a janela.\nsol.\npássaro.\nvento bom.\nrespirei fundo.\n\"vou ser uma\npessoa melhor hoje.\"\n(durou até o almoço) 😇", "Promessa de manhã 👇", "#manha", "janela, manhã, sol, promessa"),
    S("O tênis novo que dói no calcanhar 👟", "tênis novo:\nlindo.\n1h depois:\nbolha.\n2h depois:\ncoxeando.\nmas o tênis\ntá lindo 🥲", "Beleza dói 👇", "#tenis", "tênis novo, bolha, calcanhar, dor", "f"),
    S("A hora do almoço que passa voando 🍝", "hora do almoço: 1h.\nesquentar: 10 min.\ncomer: 15 min.\nlavar: 10 min.\nsobrou 25 min\npra olhar pro teto\ne agradecer 🙂", "Pausa curta, alma grande 👇", "#almoco", "almoço, trabalho, pausa, rotina"),
    S("Esquecer o guarda-chuva e chover ☔", "previsão: sol.\nsaí sem guarda-chuva.\nchuva.\ncompro um guarda-chuva\npor 40 reais.\nem casa\ntenho 6 🙂", "Cada chuva um guarda-chuva 👇", "#chuva", "guarda-chuva, chuva, esquecer, previsão"),
    S("O grupo da família às 7h da manhã 👪", "7h da manhã.\n\"bom dia, família!\"\nimagem de flor.\n\"Deus abençoe!\"\n47 mensagens\nantes do café.\ne eu respondo\n\"bom dia!\" 🙂", "Todo grupo tem isso 👇", "#familia", "grupo da família, bom dia, whatsapp, rotina"),
    S("Dividir a conta e pagar mais 💳", "dividimos a conta\npor igual.\neles pediram\ncarne e vinho.\neu pedi\num suco.\nmatemática de\namiga boazinha 😭", "Nunca erra pra mim 👇", "#conta", "dividir conta, restaurante, amigos, dinheiro", "f"),
    S("Ficar parada olhando a geladeira vazia 🥲", "geladeira:\nketchup,\numa cebola,\nágua.\n\"a gente precisa\nir ao mercado.\"\n\"amanhã.\"\n(amanhã: pizza) 🍕", "Planejamento de adulto 👇", "#mercado", "geladeira, mercado, pizza, adulto"),
    S("Ver o próprio vídeo e se achar estranha 🎥", "assisti o vídeo\nque gravei.\n\"minha voz é assim?\"\n\"meu sorriso é assim?\"\n\"quem é essa?\"\nnão posto.\nguardo\nnos rascunhos 🙂", "Nos rascunhos pra sempre 👇", "#video", "vídeo, voz, rascunho, vergonha", "f"),
    S("Lembrar de algo importante no chuveiro 🚿", "tava no banho.\ntive a melhor ideia\nda vida.\nsaí.\nenxuguei.\nesqueci.\nnunca mais\nvou lembrar 😭", "O banho rouba ideias 👇", "#ideia", "banho, ideia, esquecer, cérebro"),
    S("Falar \"já te mando\" e esquecer 📨", "\"já te mando o arquivo!\"\n(3 dias)\n\"e o arquivo?\"\n\"ah, é!\"\n\"já te mando.\"\n(5 dias)\nsó mando\nquando cobram 🙂", "Rotina de todo trabalho 👇", "#trabalho", "já te mando, arquivo, esquecer, trabalho"),
    S("O cabelo que só fica bom no dia do cancelamento 💇", "dia de sair:\ncabelo ruim.\ndia de ficar em casa:\ncabelo perfeito.\nninguém vê.\ntiro foto\npra provar 😭", "O cabelo é do contra 👇", "#cabelo", "cabelo, sair, casa, vaidade", "f"),
    S("Ver stories sem ninguém saber 👀", "abro o perfil.\nvejo tudo.\nnão curto.\nnão comento.\nnão deixo rastro.\nsou o fantasma\ndas redes 😈", "Detetive silencioso 👇", "#stories", "stories, rede social, curtir, espiar"),
    S("A fruta que amadurece quando eu não como 🍌", "comprei bananas.\nverdes.\nespero 2 dias.\nfui dormir.\nacordei:\ntodas pretas.\nnão existe\no ponto certo 😭", "Ninguém acerta o ponto 👇", "#banana", "banana, fruta, maduro, mercado"),
    S("Olhar a hora no celular e ficar sem entender 📱", "pego o celular\npra ver as horas.\nvejo 3 notificações.\nrespondo.\nabro o feed.\n20 minutos depois:\n\"que horas são?\" 💀", "O celular me engole 👇", "#celular", "celular, hora, notificação, distração"),
    S("A emoção de escolher o sabor do sorvete 🍦", "\"vou de chocolate.\"\n\"ah, o de morango\ntá lindo.\"\n\"a bola de baunilha\ntambém...\"\n\"o moço me olha.\"\n\"pode ser chocolate.\" 🙂", "Dilema eterno 👇", "#sorvete", "sorvete, sabor, indecisão, doce"),
    S("Dormir no sofá e acordar torta 🛋️", "\"vou só descansar\nos olhos.\"\nacordei no sofá,\ncom torcicolo,\nTV ligada,\ncelular na cara,\nsem saber\nse é de dia 😭", "Resultado de descansar os olhos 👇", "#sofa", "sofá, dormir, torcicolo, descanso"),
    S("Cantar no carro como se fosse show 🎤", "estou sozinha no carro.\ntoca a minha música.\nvolume no máximo.\ncanto com tudo.\nparo no sinal.\nal pessoa ao lado\nme olha 🙂", "Show no trânsito 👇", "#carro", "carro, cantar, música, sinal", "f"),
    S("O botão de soneca é meu melhor amigo ⏰", "\"só mais 5 minutos.\"\n\"só mais 5.\"\n\"mais 5.\"\n\"agora vai.\"\nlevantei 1h depois.\nsem café.\ncom pressa.\ncom culpa 😭", "Melhor amigo e inimigo 👇", "#soneca", "soneca, alarme, manhã, preguiça"),
    S("Falar \"vou só dar uma olhada\" na loja 🛒", "\"só vou olhar.\"\nolho.\n\"essa blusa é linda.\"\n\"essa calça também.\"\n\"vou provar.\"\nsaio com 3 sacolas\ne culpa nenhuma 😇", "Só uma olhadinha 👇", "#compras", "loja, compras, olhar, impulso", "f"),
    S("Gravar áudio e apagar 5 vezes 🎙️", "gravo o áudio.\nouvo.\n\"estranho.\"\napago.\ngravo de novo.\n\"voz esquisita.\"\napago.\nenvio:\n\"oi.\" 🙂", "Nunca fica bom 👇", "#audio", "áudio, gravar, apagar, vergonha"),
    S("O primeiro dia de dieta 🥗", "segunda-feira:\ndieta.\nsalada no almoço.\nsalada na janta.\nterça:\npãozinho.\nquarta:\npizza.\nquinta:\n\"recomeço segunda.\" 😭", "Toda segunda eu recomeço 👇", "#dieta", "dieta, segunda, salada, recomeço"),
    S("Pegar o ônibus errado e ir até o fim 🚌", "peguei o ônibus errado.\nfiquei com vergonha\nde descer.\nfui até o fim\ndo trajeto.\nvolto\npor outro caminho.\nconheci 3 bairros novos 🙂", "Turismo grátis 👇", "#onibus", "ônibus, errar, trajeto, vergonha"),
    S("Descobrir uma música nova às 3h 🎧", "3h da manhã.\nachei uma música\nlinda.\nouço 14 vezes.\n\"melhor música\nda minha vida.\"\nmanhã seguinte:\n\"é só ok.\" 😅", "A madrugada engana 👇", "#musica", "música, madrugada, descobrir, repeat"),
    S("Esquecer onde estacionou 🚗", "sai do shopping.\n\"cadê o carro?\"\nandar B.\nandar C.\nandar A.\napertei o botão da chave\numa 20 vezes.\nachei.\nera o carro\nao lado do meu 😭", "Sempre o carro ao lado 👇", "#estacionamento", "carro, estacionar, esquecer, shopping"),
    S("Ficar com o gosto de pasta na boca 🪥", "tô quase dormindo.\nlembro: sem escovar.\nlevanto.\nescovo.\nvolto pra cama.\nsono\nfoi embora 😭", "O sono vai e não volta 👇", "#sono", "escovar dente, sono, cama, rotina"),
    S("A conversa de elevador com o porteiro 🏢", "\"bom dia!\"\n\"bom dia! Tudo certo?\"\n\"tudo.\"\n\"que bom!\"\ntodo dia,\nmesma conversa.\nainda assim\né meu melhor momento 🥹", "Respeita o porteiro 👇", "#porteiro", "porteiro, prédio, bom dia, rotina"),
    S("Esquecer o carregador e viver no 1% 🔋", "saí sem carregador.\ncelular:\n40%.\n20%.\n10%.\nmodo economia.\nmodo avião.\ncelular de pedra.\nlembrei\nque viver é possível 🙂", "Ensino de vida 👇", "#carregador", "carregador, bateria, celular, esquecer"),
    S("Ouvir o barulho da casa à noite 🏠", "3h.\nbarulho na cozinha.\nfico imóvel.\nrezando.\nacendo a luz.\né a geladeira.\nde novo.\nnão durmo\nmais 😭", "Todo barulho vira filme de terror 👇", "#noite", "barulho, noite, casa, medo"),
    S("A cor da roupa que muda na lavagem 👕", "lavei a roupa branca\ncom 1 meia vermelha.\nadivinha?\ntudo\nrosa.\nnão tem volta.\nmoda nova\nem casa 😭", "Moda rosa não planejada 👇", "#lavanderia", "roupa branca, meia vermelha, lavagem, rosa", "f"),
    S("O horário em que o sol bate na tela 🌞", "\"vou ver o celular\nna varanda.\"\nsol na tela.\nnão enxergo nada.\nme mexo.\nainda não.\nvolto pra dentro.\nsem ver nada 🙂", "Sol vs tela, 0x1 👇", "#sol", "sol, celular, varanda, tela"),
    S("A fila do banheiro no show 🚻", "fila do banheiro:\n40 minutos.\nentrei.\nlavei a mão.\nsaí.\nperdi 3 músicas.\nvaleu a pena?\nvaleu 😭", "Todo show tem isso 👇", "#show", "show, banheiro, fila, festival", "f"),
    S("Cabelo no ralo, de novo 🚿", "limpei o ralo.\n\"nossa, tanto cabelo.\"\n3 dias depois:\nde novo.\nnão sou careca.\nmas o ralo\nacha que sou 😭", "O ralo é guloso 👇", "#ralo", "ralo, cabelo, banheiro, limpeza"),
    S("Tentar acordar cedo no fim de semana 🌅", "domingo, 6h.\nacordei sozinha,\nanimada.\ncorro pra rua.\nlinda manhã.\nvolto 7h.\ndurmo até\nmeio-dia 😴", "A natureza me engana 👇", "#domingo", "domingo, acordar cedo, manhã, dormir"),
    S("Pensar numa resposta 2 horas depois 💭", "alguém me disse\numa coisa chata.\nfiquei sem reação.\n2h depois:\nachei a resposta\nperfeita.\ntarde demais\npra usar 😭", "A resposta chega tarde 👇", "#resposta", "resposta, discussão, tarde, pensamento", "f"),
    S("A conta de cabeça que só dá certo no celular 🧮", "\"quanto é\n17 × 6?\"\n\"calma.\"\n\"101?\"\n\"102.\"\n\"ah.\"\nabri a calculadora\ndo celular\npra 2+2 🙂", "A calculadora vive no bolso 👇", "#matematica", "conta, matemática, calculadora, cérebro"),
    S("Dizer \"não tô com fome\" e roubar da sua comida 🍕", "\"não quero nada.\"\npedi uma pizza.\n\"tá bom,\num pedacinho.\"\n\"só mais um.\"\ncomi 4.\n\"não tô com fome.\" 😇", "Sou assim, aceita 👇", "#pizza", "pizza, fome, dividir, comida"),
    S("Rir de piada interna que ninguém entende 😂", "eu e minha amiga:\nrindo do nada.\nninguém entende.\nnem precisa.\né 14 anos\nde piada interna\nque só a gente entende 🥹", "Amizade de longa data 👇", "#amizade", "piada interna, amiga, risada, amizade", "f"),
    ["LISTA: COISAS QUE TODO\nPASSAGEIRO DE ÔNIBUS FAZ:", "1. Olhar pela janela\ncomo se fosse filme.", "2. Fingir que dorme\npra não dar lugar.", "3. Ver o ponto\n3 segundos tarde.", "4. Apertar o botão\ntodo mundo junto.", "5. Descer correndo\nsem olhar."],
    ["COISAS QUE TODO\nMUNDO FAZ NA COZINHA:", "1. Abrir a geladeira\nsem fome.", "2. Provar a comida\nantes de servir.", "3. Esquecer\nalgo no fogo.", "4. Comer em pé,\nsem prato.", "5. Falar\n\"depois eu lavo\"."],
]

# Приведение списков-плашек к тому же формату, что в br4 (S с text=list)
_LISTS = [i for i, s in enumerate(STORIES) if isinstance(s, list)]
for i in _LISTS:
    STORIES[i] = S("Coisas que todo mundo faz 😅", STORIES[i], "Marca quem faz isso 👇", "#vidareal", "lista, coisas do dia a dia, vida real")

# Недостающие истории до 100 добираются вариациями формата «ninguém: / eu:» ниже (темы не пересекаются с выше)
_EXTRA = [
    ("Ninguém: / Eu: cantando o refrão errado 🎤", "ninguém:\neu:\ncanto o refrão\ncom toda a confiança\ne a letra\ncompletamente errada 😭", "Cantei errado por anos 👇", "#musica", "música, letra errada, cantar, humor"),
    ("Ninguém: / Eu: contando os dias pro feriado 📅", "ninguém:\neu:\n\"faltam 37 dias\npro feriado.\"\n\"faltam 36.\"\n\"faltam 35.\"\n(trabalho: 0) 🙂", "Feriado, volta logo 👇", "#feriado", "feriado, contar dias, trabalho, ansiedade"),
    ("Ninguém: / Eu: fazendo plano que nunca faço 🗓️", "ninguém:\neu:\n\"esse ano eu\nvou acordar cedo,\nvou treinar,\nvou ler,\nvou organizar tudo.\"\n(dia 3: preguiça) 😇", "Planos de janeiro 👇", "#planos", "planos, ano novo, preguiça, rotina"),
    ("Esperar a pessoa responder no grupo 💬", "mandei no grupo:\n\"alguém sabe\nonde fica?\"\n(10 minutos)\nninguém.\n(30 minutos)\nninguém.\n(1h)\n\"mds, que sono\" 😅", "O grupo dorme 👇", "#grupo", "grupo, whatsapp, esperar, silêncio"),
    ("Descascar a laranja e jogar o prato fora 🍊", "tô descascando\na laranja.\nsem pressa.\ncomeço pelo lado.\nrasgo no meio.\nsuja a mão.\nsuja a mesa.\nmas tá gostosa 😅", "Laranja: 1, eu: 0 👇", "#laranja", "laranja, descascar, fruta, bagunça"),
    ("O som da chave na porta, à noite 🔑", "ouço a chave\nna porta.\nmeu coração:\n\"quem é?\"\né minha mãe.\n\"não sabia\nque você tava em casa.\"\n🙂 eu moro aqui", "Susto de família 👇", "#familia", "chave, porta, mãe, susto", "f"),
    ("Arrumar a cama e deitar nela 5 minutos depois 🛏️", "arrumei a cama.\nlençol esticado.\ntravesseiro perfeito.\n5 minutos depois:\ndeitei.\nbagunça\nde novo 😭", "Cama arrumada dura pouco 👇", "#cama", "cama, arrumar, lençol, rotina"),
    ("Ver a hora e fazer conta de quanto dá pra dormir 🧮", "são 1h.\nacordo às 7h.\ndá pra dormir 6h.\n1h15:\ndá pra dormir 5h45.\n2h:\ndá pra dormir 5h.\nainda acordada 😭", "A matemática do insone 👇", "#insonia", "insônia, dormir, conta, madrugada"),
    ("Entrar no mercado só pra ver o preço 🛒", "\"só vou ver\no preço.\"\nvi.\n\"nossa, subiu.\"\nolhei outro.\n\"também.\"\nsaí\nsem levar nada,\ncom o coração apertado 🥲", "Preço de mercado 👇", "#mercado", "mercado, preço, inflação, compras"),
    ("O pão que acabou quando eu cheguei 🥖", "cheguei na padaria\nàs 18h.\n\"acabou o pão.\"\n\"e o de ontem?\"\n\"também.\"\njanta:\nbolacha 🙂", "Sempre acaba 👇", "#padaria", "pão, padaria, acabar, janta"),
    ("Ficar sem assunto na primeira conversa 😶", "\"e aí, tudo bem?\"\n\"tudo.\"\n\"o que você faz?\"\n\"trabalho.\"\n\"legal.\"\nsilêncio.\n\"calor, né?\"\n\"nossa.\" 🙂", "Papo furado de ouro 👇", "#conversa", "conversa, silêncio, assunto, vergonha"),
    ("Perder a vontade de sair quando chega a hora 🏠", "\"vamos sair?\"\n\"bora!\"\n(semana inteira esperando)\ndia do evento:\n\"ai, será que vale\na pena?\"\nvale.\nmas o sofá chama 😭", "O sofá é mais forte 👇", "#sair", "sair, sofá, preguiça, amigos"),
    ("O barulho do vizinho de cima 🏢", "toc toc toc.\n\"o que ele tá fazendo?\"\ntoc toc toc.\n\"andando?\"\ntoc toc toc.\ncriei 4 teorias.\nnenhuma\nfaz sentido 😭", "Prédio é um mistério 👇", "#vizinho", "vizinho, barulho, prédio, mistério"),
    ("Escrever \"kkk\" sem nem sorrir 😐", "recebo uma mensagem\nengraçada.\n\"kkkkkk\"\n(rosto sério)\n\"rindo muito\"\n(rosto sério)\no bom humor\né só no teclado 🙂", "Todo mundo faz 👇", "#kkk", "kkk, rir, mensagem, humor"),
    ("O brigadeiro que ninguém come cedo 🍫", "fiz brigadeiro\npra festa.\nainda na panela:\ncomi 10.\nmoldei.\nsó 14 chegam\nà festa.\nos outros?\nse foram 😇", "Cozinheiro tem direito 👇", "#brigadeiro", "brigadeiro, festa, doce, cozinha"),
    ("Chegar no trabalho e já querer ir embora 🏢", "chego 8h.\n\"hoje vai ser\nbom.\"\n8h05: e-mail.\n8h10: reunião.\n8h20: \"quando\né sexta?\" 😭", "Toda segunda 👇", "#trabalho", "trabalho, segunda, reunião, cansaço"),
    ("Tentar tirar foto bonita sem aparecer duplo queixo 📸", "ângulo de cima.\nângulo de baixo.\nluz da janela.\nsem sorrir.\ncom sorriso.\nsaiu\nmelhor a foto\nque saiu errada 🙂", "A melhor é sempre a errada 👇", "#foto", "foto, ângulo, selfie, vaidade", "f"),
    ("A mãe perguntando se comi 👩", "\"você comeu?\"\n\"comi, mãe.\"\n\"o que comeu?\"\n\"arroz.\"\n\"só arroz?\"\n\"e feijão.\"\n\"come mais!\" 🥹", "Amor de mãe é assim 👇", "#mae", "mãe, comer, família, amor"),
    ("Esquecer o nome da música que não sai da cabeça 🎵", "tem uma música\nna minha cabeça.\nsó o \"lá lá lá\".\nnão lembro\nnome nem letra.\nlevo 3 dias\npra achar 😭", "Aquele refrão sem nome 👇", "#musica", "música, cabeça, esquecer, refrão"),
    ("O cheiro da comida de casa de longe 🍲", "entro no prédio.\ncheiro de feijão.\n\"é lá em casa?\"\nsubo.\né o vizinho.\nmas o coração\njá estava satisfeito 🥹", "Cheiro de casa 👇", "#comida", "feijão, cheiro, comida de casa, saudade"),
    ("Dizer \"vou limpar\" e só olhar a bagunça 🧺", "\"hoje eu limpo.\"\nolho a bagunça.\nfaço um café.\nolho de novo.\ncomeço pelo lado esquerdo.\nlevo 2 horas\npra guardar 1 meia 😭", "Começar é a parte difícil 👇", "#limpeza", "limpar, bagunça, preguiça, casa", "f"),
    ("Responder \"tudo bem e você?\" no automático 🤖", "\"oi, tudo bem?\"\n\"tudo e você?\"\n\"tudo!\"\n(ninguém tá bem,\nninguém quer\nfalar disso agora) 🙂", "Piloto automático 👇", "#oi", "tudo bem, automático, conversa, humor"),
    ("A internet cai bem na hora do final do filme 📶", "filme ótimo.\n1h50 de história.\nfaltam 5 minutos.\n\"carregando...\"\n\"carregando...\"\no final fica\npara a imaginação 😭", "Sempre no final 👇", "#internet", "internet, filme, carregando, final"),
    ("Acordar de madrugada e olhar a hora, aliviada 😮‍💨", "acordei.\n\"que horas são?\"\n4h.\n\"ainda dá\npra dormir 3h!\"\nfelicidade\nde quem ganhou\num presente 🥹", "Melhor sensação do mundo 👇", "#sono", "acordar, madrugada, dormir, alívio"),
    ("O prato que parecia pequeno e era grande 🍽️", "\"vou me servir\num pouquinho.\"\npilha de comida.\n\"não vou comer tudo.\"\ncomi.\nainda quis repetir 😇", "Meu pouquinho é grande 👇", "#comida", "prato, comida, repetir, fome"),
    ("O primeiro dia de aula do ano 🎒", "primeiro dia:\ncaderno novo.\ncaneta nova.\nletra bonita.\nsemana 2:\nletra de médico.\nsemana 3:\ncaderno sumiu 😭", "Todo ano igual 👇", "#escola", "escola, caderno, primeiro dia, rotina"),
    ("Fingir que sei o caminho 🗺️", "\"eu sei\no caminho.\"\n(abro o mapa\nescondido)\n\"vira aqui!\"\n(estou perdida)\n\"é por aqui, confia.\"\n(não sabia) 😅", "Confia no processo 👇", "#caminho", "caminho, mapa, perdido, humor", "f"),
    ("Pedir desculpa pra cadeira que bati 🪑", "bati o dedinho\nna cadeira.\ndor insana.\nfalei:\n\"desculpa.\"\npra cadeira.\nela não respondeu.\nmas eu tava errada 😭", "Pedir desculpa é automático 👇", "#dedinho", "dedinho, bater, cadeira, dor"),
    ("Olhar o saldo antes de pedir comida 💳", "abro o app de comida.\nescolho.\n\"quanto dá?\"\nolho o saldo.\nfecho o app.\nfaço miojo\nde novo 🥲", "Adulto de verdade 👇", "#saldo", "saldo, comida, dinheiro, miojo"),
    ("A fruta que sempre cai do prato 🍇", "uva.\nplim!\nno chão.\n\"não vou pegar.\"\npego.\nlavo.\ncomo.\nregra dos 5 segundos\né uma lei 😇", "Regra dos 5 segundos 👇", "#uva", "uva, chão, regra, fruta"),
    ("O chinelo que some quando preciso 🩴", "preciso do chinelo.\nprocuro.\nembaixo da cama,\nna sala,\nna cozinha.\nachei: um pé\nno quintal\ne outro no banheiro 💀", "Cada pé em um lugar 👇", "#chinelo", "chinelo, procurar, casa, bagunça"),
    ("Quando o café esfria e eu esqueço 🥲", "faço o café.\nvou pegar\no celular.\nvolto:\nfrio.\nesquento.\nesqueço.\nfrio.\nbebo gelado\ncom orgulho 😭", "Café esquecido 👇", "#cafe", "café, esquecer, esfriar, manhã"),
    ("Planejar a vida no banho 🚿", "no banho\neu sou:\nCEO,\ncantora,\nviajante.\nfora do banho\nsou eu mesma\ncom toalha molhada 😅", "Banho: sala de reunião 👇", "#banho", "banho, planos, sonhar, rotina", "f"),
    ("Ficar com sono só na hora de estudar 📚", "livro aberto.\nsono.\ncelular na mão.\nnão sono.\nlivro fechado.\nsono volta.\nsó vem\nquando é útil 😭", "Sono seletivo 👇", "#estudar", "estudar, sono, livro, preguiça"),
    ("Encontrar a pessoa no mercado e fingir que não vi 🛒", "vejo a pessoa\nno corredor.\nvolto.\npego outro caminho.\nvolto.\nessa pessoa\nme viu.\nnos olhamos.\n\"oi!\" 😶", "Todo mercado tem isso 👇", "#mercado", "mercado, encontrar, fingir, vergonha"),
    ("Esquecer o que ia pesquisar quando abri o navegador 🌐", "abro o navegador\npra pesquisar\nalgo importante.\npágina carrega.\nbranco.\n\"o que era?\"\npesquiso:\n\"que horas são\" 💀", "Aba aberta, mente vazia 👇", "#internet", "pesquisar, esquecer, navegador, cérebro"),
    ("A voz de atendimento que eu uso no telefone ☎️", "toca o telefone.\ndesconhecido.\nsolto a voz\nmais fina\ne educada:\n\"alô, boa tarde!\"\ndesligo:\nvoz normal 🙂", "Voz de telefone 👇", "#telefone", "telefone, voz, atender, rotina", "f"),
    ("A vontade de trocar de vida às 17h30 💼", "17h30.\n\"vou vender coxinha\nna praia.\"\n17h45:\n\"vou abrir\numa pousada.\"\n18h:\n\"até amanhã.\"\n(volto igual) 😅", "Planos de fim de expediente 👇", "#trabalho", "trabalho, mudar de vida, fim de expediente, sonho"),
    ("Contar até 3 pra tomar banho gelado 🥶", "ligo o chuveiro.\n\"1...\"\n\"2...\"\n\"2 e meio...\"\n\"3!\"\ngrito.\nacostumo.\nsaio\ncom orgulho 😤", "Coragem de inverno 👇", "#banho", "banho gelado, frio, chuveiro, coragem"),
    ("O dia que eu quis ser adulta de verdade 🧾", "\"hoje vou ser\nadulta.\"\npaguei 3 contas.\nlavei a roupa.\norganizei a agenda.\n\"que cansaço.\"\npeguei sorvete\npra recompensar 🍦", "Adulta por um dia 👇", "#adulta", "adulta, contas, rotina, sorvete", "f"),
    ("Sentir fome só depois de guardar a comida 🍛", "guardei tudo.\nlavei a louça.\napaguei a luz.\nsentei.\n\"tô com fome.\"\nabro tudo\nde novo 😭", "A fome é sacana 👇", "#fome", "fome, comida, cozinha, louça"),
]
for _t in _EXTRA:
    STORIES.append(S(*_t) if len(_t) == 5 else S(*_t[:5], _t[5]))

STORIES = STORIES[:100]      # написано с запасом, берём первые 100 (оба списка внутри)
assert len(STORIES) == 100 and sum(isinstance(s["text"], list) for s in STORIES) == 2, len(STORIES)


def _assign() -> list[str]:
    """Реф (музыка и длина) по объёму текста, ≈ 23 знака в секунду; среди подходящих — наименее использованный; списки — tt_milana."""
    uses = {k: 0 for k in _DUR}
    out = []
    for s in STORIES:
        t = s["text"]
        if isinstance(t, list):
            out.append("tt_milana")
            continue
        need = len(t) / 23
        ok = [k for k, d in _DUR.items() if need <= d <= need + 1.7] or ["tt_sofiia"]
        ref = min(ok, key=lambda k: (uses[k], _DUR[k]))
        uses[ref] += 1
        out.append(ref)
    return out


REFS = _assign()
