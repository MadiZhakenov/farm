#!/usr/bin/env python3
"""100 нейтральных каруселей pt-BR (микс слайдов разных проектов), 5 слайдов 3:4 → output/neutral_car_100 (neutral_NNN_s1..s5.jpg).
Текст — только подписи без продукта; подписи у каждой сцены в 3–4 вариантах, заголовки по темам; ни одна пара (заголовок + набор подписей) не повторяется."""
import random, sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_neutral_car as N
CAP = {
 "knit": ["tricotar errando 12 vezes", "aprender um ponto novo por semana", "fazer um cachecol que nunca termina", "novelo de lã é terapia"],
 "tea_new": ["usar a xícara bonita sem motivo nenhum", "uma xícara nova muda a manhã", "desembrulhar algo só pra mim", "chá na louça boa, hoje"],
 "tomato": ["ver o tomateiro dar tomate", "colher o primeiro tomate da varanda", "regar as plantas antes do café", "cuidar de algo que cresce"],
 "cross": ["palavras cruzadas com café", "treinar a cabeça com cruzadas", "uma tarde só com caneta e papel", "errar a cruzada e rir"],
 "bed_coffee": ["café na cama, sem pressa", "dormir cedo, sem culpa", "cobertor, café e silêncio", "domingo debaixo da coberta"],
 "win_tea": ["tomar chá olhando a janela", "ficar 10 minutos parada, sem celular", "plantinhas na janela do quarto", "uma pausa que ninguém vê"],
 "tote": ["feira de manhã, sem pressa", "voltar com a sacola cheia", "pão fresco e flores na sacola", "comprar só o que vai usar"],
 "dough": ["fazer o pão do zero", "esperar a massa crescer", "sovar a massa e esvaziar a cabeça", "cozinhar sem receita, só com carinho"],
 "peony": ["uma flor muda o seu dia", "caminhar no parque ver as flores", "parar pra sentir o cheiro", "primavera dentro do peito"],
 "read": ["ler 10 páginas antes de dormir", "um livro e uma luz quentinha", "dormir cedo é luxo", "terminar o livro que comecei em março"],
 "herbs": ["cuidar de ervas na janela", "manjericão fresco na janela", "chá de hortelã do próprio vaso", "uma horta pequena, um orgulho grande"],
 "bread": ["pão quentinho saindo do forno", "o cheiro de pão pela casa", "assar o próprio pão, finalmente", "pão e manteiga, vida boa"],
 "market": ["conhecer a feira do bairro", "pêssego da feira é outro nível", "escolher fruta como se fosse ritual", "sábado de feira e conversa"],
 "nursery": ["olhar planta nova", "voltar da loja de plantas com mais uma", "passar a tarde entre as folhas", "nunca é planta demais"],
 "balcony": ["café na varanda", "manhã de varanda e manta", "ver a cidade acordar", "ficar na varanda até esfriar o café"],
 "truck_cab": ["dirigir sem destino, só com café", "estrada, rádio baixinho e café", "tem dia que só precisa de estrada"],
 "truck_walk": ["caminhar até o trabalho, quietinho", "começar o dia sem pressa", "ir até lá, um passo de cada vez"],
 "shoes": ["tirar o salto e respirar", "chegar em casa e tirar o sapato", "melhor parte do dia: descalça"],
 "sweater": ["separar o casaco bom", "escolher a roupa com calma", "o suéter que abraça"],
}
CAP["peony"] = ["uma flor muda o seu dia", "caminhar no parque ver as flores", "parar pra sentir o cheiro", "primavera dentro do peito"]
SOFT = ["bed_coffee", "tea_new", "read", "win_tea", "knit", "cross", "balcony"]
OUT = ["peony", "market", "tote", "tomato", "herbs", "nursery", "balcony"]
HOME = ["dough", "bread", "tea_new", "knit", "cross", "win_tea", "bed_coffee", "herbs"]
ANY = list(CAP)
TITLES = [  # (заголовок, сцена обложки, допустимые сцены для слайдов)
 ("5 coisas pequenas que melhoram\nmeu dia", "bed_coffee", ANY), ("meu domingo perfeito\nnão tem plano", "peony", ANY),
 ("hobbies que me salvaram\nesse ano", "cross", HOME), ("o que eu faço no lugar\nde rolar o celular", "read", ANY),
 ("pequenos rituais\nda manhã", "win_tea", SOFT + OUT), ("coisas que ninguém avisa\nsobre crescer", "truck_walk", ANY),
 ("sinais de que você está\nse cuidando melhor", "tea_new", ANY), ("coisas simples que\nvalem mais que viagem", "balcony", ANY),
 ("minha rotina de\nfim de semana", "dough", ANY), ("5 hábitos baratos\nque mudaram minha cabeça", "read", ANY),
 ("o que faz meu dia\nter graça", "tomato", ANY), ("como eu descanso\nsem culpa", "bed_coffee", SOFT),
 ("vida devagar,\nsem culpa", "knit", SOFT + HOME), ("coisas que me deixam\nem paz", "herbs", ANY),
 ("pausas que\nsalvam o dia", "win_tea", SOFT + OUT), ("pequenas alegrias\nque ninguém vê", "peony", ANY),
 ("começar o dia\nsem pressa", "balcony", SOFT + OUT), ("o que eu aprendi\nesse ano", "cross", ANY),
 ("5 jeitos de\nrecarregar", "bed_coffee", ANY), ("rotina que\ncabe na vida real", "tote", ANY),
 ("o luxo é\nter tempo", "win_tea", ANY), ("pequenos prazeres\nque eu não largo", "tea_new", ANY),
 ("coisas que fazem\ncasa virar lar", "herbs", HOME), ("tarde perfeita\nem 5 passos", "cross", ANY),
 ("me desacelerando\naos poucos", "truck_cab", ANY),
]
def main(n=100):
    rng = random.Random(100)
    out = ROOT / "output" / "neutral_1_100"; out.mkdir(parents=True, exist_ok=True)
    seen, meta = set(), []
    i = 0
    while i < n:
        title, cs, pool = rng.choice(TITLES)
        scenes = rng.sample([s for s in pool if s != cs], 4)
        caps = tuple((s, rng.choice(CAP[s])) for s in scenes)
        key = (title, tuple(c for _, c in caps))
        if key in seen: continue
        seen.add(key); i += 1
        N.build(i, (title, cs, list(caps)), out, rng)
        meta.append(dict(n=i, title=title.replace("\n", " "), slides=[c for _, c in caps]))
    (out / "_texts.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print("готово", i, out)
if __name__ == "__main__":
    main()
