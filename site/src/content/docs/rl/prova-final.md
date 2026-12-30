---
title: "8.20 · R180 · A prova final"
description: "Na validação, a rede ganhava do LQR em quase tudo. Na prova final, com 1.800 robôs novos por cena, ela perdeu no degrau. Eu tinha escrito a regra antes, então valeu…"
---

Na validação, a rede ganhava do LQR em quase tudo. Na prova final, com 1.800 robôs novos, ela perdeu no degrau. Eu tinha escrito a regra **antes** de rodar, então valeu: reprovada. Três dias de consertos depois, veio a segunda prova.

Como decidir, sem se enganar, que um controle é melhor que **todos** os outros? Este capítulo monta a prova, aplica a regra e conta o que ela não prova. Tudo é simulação.

**Antes de começar:** [Estatística: ele é melhor mesmo?](/matematica/estatistica/), [Recompensa, ambiente Gymnasium e avaliação](/rl/recompensa-e-ambiente/) e [R180 · Uma memória do ensaio inteiro](/rl/memoria-do-ensaio/).

## Escreva a regra antes

Depois de ver os números, sempre dá para achar uma conta em que o seu favorito ganha. Troque a cena, tire um robô "esquisito", some tudo. Por isso o regulamento vem primeiro. O do R180:

1. **Quem joga.** A rede candidata e os cinco clássicos: LQR, dois ajustes de MPC, MPC não linear e PID. Todos reajustados no mesmo [robô realista](/rl/robo-realista/).
2. **Onde.** Sete cenas: rampa, lombada, degrau, meia rampa, empurrão de lado, plano e robôs 50% além do sorteio. Terreno no tamanho máximo.
3. **Com quem.** 1.800 robôs nas cinco cenas em dúvida e 600 nas outras duas. Robôs que ninguém tinha usado, os mesmos para todos.
4. **Quedas.** [Teste do sinal](/matematica/estatistica/#e-quando-o-resultado-é-só-caiu-ou-não-caiu), só nos robôs que um dos dois perdeu. Há diferença se p < 0,05.
5. **Posição.** Diferença média entre os robôs em que **os dois** ficaram de pé. Há diferença se o intervalo de 95% não tem o zero.
6. **Passar** é não perder em nenhuma cena, em nada, de ninguém, e ganhar em alguma coisa. Nas **três sementes** do treino, e não só na melhor.

A candidata foi escolhida antes, pela validação. Olhou a prova, gastou a prova.

## Por que só onde os dois ficaram de pé?

Porque quem cai não tem erro de posição. Parece detalhe, mas vira o resultado do avesso. Imagine um controle A que derruba todo robô difícil. Sobram os fáceis, e a média dele fica linda:

```python
import numpy as np

rng = np.random.default_rng(0)
dureza = rng.uniform(0, 1, 2000)                       # 0 é um robô fácil, 1 é um robô horrível
erro_b = 10 + 40 * dureza + rng.normal(0, 3, 2000)     # mm
erro_a = erro_b + 2                                    # o A erra 2 mm a mais em todos os robôs
caiu_a, caiu_b = dureza > 0.60, dureza > 0.95          # e só fica de pé nos fáceis

print(f"A: {caiu_a.sum()} quedas, erro médio {erro_a[~caiu_a].mean():.1f} mm")
print(f"B: {caiu_b.sum()} quedas, erro médio {erro_b[~caiu_b].mean():.1f} mm")
os_dois = ~caiu_a & ~caiu_b
troca = (erro_b - erro_a)[os_dois]
print(f"B menos A, nos {os_dois.sum()} robôs em que os dois ficaram de pé: {troca.mean():+.1f} mm")
```

```text
A: 791 quedas, erro médio 24.0 mm
B: 100 quedas, erro médio 28.9 mm
B menos A, nos 1209 robôs em que os dois ficaram de pé: -2.0 mm
```

Pela média, o A é 5 mm mais preciso. E ele erra **mais** em cada robô, por construção. O B salvou os robôs horríveis e pagou por isso na média. O nome é **viés do sobrevivente**. Compare robô com robô, e o engano some.

Na prova de verdade isso apareceu. Nos robôs 50% além do sorteio, o MPC preciso caiu 766 vezes em 1.800, contra 353 da rede. A média dele só fala de quem ele segurou.

## A primeira prova: reprovada

Em 26/12/2026, a candidata passou só contra o PID. O que a derrubou contra o LQR foi uma cena:

| Degrau | Rede | LQR |
| --- | --- | --- |
| validação, 100 robôs | 5 | 8 |
| prova final, 1.800 robôs | **112** | **85** |

O sinal virou, com p = 0,017. [A conta está no 1.15](/matematica/estatistica/#a-validação-que-me-enganou): com 100 robôs, o pior parece melhor uma vez em quatro.

Daria para dizer que ela ganhou em posição nas sete cenas e caiu quatro vezes menos na meia rampa. É verdade. Mas a regra dizia "nenhuma derrota". Voltei para a oficina, achei o [trecho culpado](/rl/professor-que-erra/), dei [memória](/rl/memoria-do-ensaio/) à rede e aumentei as validações.

## A segunda prova

Em 29/12/2026, com outros robôs. Quedas por cena:

| Cena | Robôs | LQR | MPC preciso | MPC seguro | NMPC | PID | Rede, três sementes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| rampa | 1.800 | 47 | 101 | 45 | 88 | 363 | **27** / 44 / 36 |
| lombada | 1.800 | 188 | 257 | 228 | 373 | 561 | **159** / 154 / 180 |
| degrau | 1.800 | 89 | 98 | 97 | 73 | 383 | **59** / 63 / 53 |
| meia rampa | 600 | 52 | 67 | 63 | 81 | 268 | **3** / 4 / 3 |
| empurrão de lado | 1.800 | 97 | 102 | 90 | 100 | 274 | **82** / 89 / 71 |
| plano | 600 | 1 | 7 | 0 | 13 | 90 | **0** / 0 / 0 |
| 50% além | 1.800 | 420 | 766 | 477 | 891 | 1.272 | **353** / 367 / 369 |
| **soma** | 10.200 | 894 | 1.398 | 1.000 | 1.619 | 3.211 | **683** / 721 / 712 |
| erro de posição, mm | | 40,1 | 30,5 | 39,5 | 30,1 | 55,1 | **24,4** / 25,0 / 25,9 |

Em negrito, a candidata. A soma é bonita, mas não é a regra. A regra é robô a robô:

```python
from math import comb

def p_do_sinal(so_a, so_b):
    n = so_a + so_b
    return min(1, 2 * sum(comb(n, k) for k in range(min(so_a, so_b) + 1)) / 2**n)

CENAS = ["rampa", "lombada", "degrau", "meia rampa", "lateral", "plano", "50% além"]
SO_UM_CAIU = {                                     # (só a rede, só o rival), nos mesmos robôs
    "LQR":         [(4, 24), (49, 78), (43, 73), (2, 51), (17, 32), (0, 1), (80, 147)],
    "MPC preciso": [(3, 77), (25, 123), (32, 71), (2, 66), (19, 39), (0, 7), (11, 424)],
    "MPC seguro":  [(2, 20), (44, 113), (38, 76), (2, 62), (21, 29), (0, 0), (61, 185)],
    "NMPC":        [(0, 61), (11, 225), (35, 49), (0, 78), (17, 35), (0, 13), (8, 546)],
    "PID":         [(8, 344), (26, 428), (35, 359), (1, 266), (23, 215), (0, 90), (27, 946)],
}
for rival, pares in SO_UM_CAIU.items():
    veredito = {"ganha": [], "empata": [], "perde": []}
    for cena, (rede, outro) in zip(CENAS, pares):
        claro = p_do_sinal(rede, outro) < 0.05
        veredito["empata" if not claro else "ganha" if rede < outro else "perde"].append(cena)
    print(f"{rival:12} ganha {len(veredito['ganha'])}   perde {len(veredito['perde'])}   empata em: {', '.join(veredito['empata']) or 'nada'}")
```

```text
LQR          ganha 6   perde 0   empata em: plano
MPC preciso  ganha 7   perde 0   empata em: nada
MPC seguro   ganha 5   perde 0   empata em: lateral, plano
NMPC         ganha 6   perde 0   empata em: degrau
PID          ganha 7   perde 0   empata em: nada
```

Nenhuma derrota em quedas. Na posição, a candidata ganha em 34 das 35 comparações e empata em uma: contra o MPC preciso nos robôs 50% além, com −1,0 ± 1,2 mm. Somando, são 65 vitórias, 5 empates e nenhuma derrota. As outras duas sementes empatam mais vezes e também não perdem nenhuma. **Aprovada.**

![Robôs que só um dos dois derrubou, em cada cena, contra o LQR e contra o NMPC](/midia/r180-prova-pares.png)

_Só os robôs em que os dois controles discordam. Leonardo Araujo dos Santos, CC BY 4.0._

Mexa na prova. Cada quadradinho é um robô:

<cena-3d nome="prova-pareada"></cena-3d>

Com 100 robôs, quase toda vantagem some. Ela continua existindo; quem ficou cega foi a prova.

## A regra é justa com a rede?

Ela é dura. Suponha uma rede **exatamente igual** a um rival. Em cada comparação, a chance de perder por puro azar é de 2,5%: metade dos 5% de alarme falso. São 14 comparações por rival (quedas e posição em sete cenas). Se fossem independentes, a chance de escapar de todas seria

$$
0{,}975^{14}\approx70\%
$$

Uma gêmea do LQR reprovaria três vezes em dez, só com uma semente. Por isso "não perder em nada" pede ser melhor de verdade, e não igual.

A mesma conta avisa do outro lado: em 70 comparações, algumas **vitórias** também podem ser sorte. Contra o LQR no empurrão de lado, o p foi 0,044. Sozinha, essa não me convenceria. O que convence é o conjunto, sem uma derrota, em três sementes.

## O que esta prova não prova

- **Nada sobre o robô de verdade.** O motor, o atrito e os atrasos do simulador são estimativas, e o R180 ainda não foi montado.
- **Que PPO vence controle clássico.** Quase tudo veio de imitar um professor que conhece cada robô sorteado. E o professor é um LQR com privilégios, com um MPC não linear ajudando no degrau. Sem controle clássico, esta rede não existiria.
- **Que não existe clássico melhor.** Existe o melhor que eu soube ajustar, com os mesmos sensores e robôs.
- **Que as sementes são independentes.** Elas descendem da mesma receita, corrigida várias vezes olhando os mesmos defeitos.
- **Que ela vence em tudo.** Cinco empates são cinco empates.

E lembre do preço. O LQR cabe em uma linha e responde em 0,07 ms. A rede pesa 199 kB, leva 4 ms e precisou de um simulador inteiro. Num piso plano, os dois empatam em quedas. Escolha o LQR.

## Onde isso falha

Robô gasto não volta. Esta prova já não serve para a próxima rede: eu sei o que aconteceu nela, e qualquer mudança que eu fizer agora carrega essa informação. A próxima precisa de um bloco novo. É caro, e é o preço de poder acreditar no resultado.

## Mude e preveja

No programa da regra, some as sete cenas de cada rival e aplique o teste do sinal uma vez só. Contra o LQR são 195 contra 406. O veredito é mais forte ou mais fraco que o cena por cena? E o que ele esconde?

<details>

<summary>O que aparece</summary>

Muito mais forte: p de 5 × 10⁻¹⁸. E esconde quase tudo. A soma não mostra o empate no plano, nem que a vitória no empurrão de lado é apertada. Pior: cenas com mais robôs mandam mais, e uma derrota no plano sumiria embaixo das lombadas. A soma é um bom resumo e um péssimo juiz.

</details>

## Treino rápido

1. Em 1.800 robôs, os dois controles caíram nos mesmos 30, e em nenhum outro. Quem é melhor?
2. Por que a posição só conta os robôs que os dois seguraram?
3. A melhor das três sementes passou, e as outras não. Pela regra, passou?
4. Dá para usar os robôs da prova para escolher a próxima rede?
5. O p deu 0,04 em uma de 70 comparações. É descoberta?

<details>
<summary>Respostas do treino</summary>

1. Empate. Nenhum robô separa os dois
2. Para não premiar quem derruba os robôs difíceis
3. Não. Uma semente boa pode ser sorte
4. Para escolher, sim. Para provar, nunca mais
5. Sozinha, não. Espera-se que algumas passem de 0,05 por azar

</details>

## Exercícios

**1.** No degrau, 35 robôs caíram só com a rede e 49 só com o NMPC. Qual o veredito?

<details>
<summary>Resposta 1</summary>

O teste do sinal dá p = 0,16: empate. São 40% mais quedas de um lado, e ainda assim a sorte explica.

</details>

**2.** Um colega propõe uma regra mais simples: ganha quem tiver a menor soma de quedas. Construa um caso em que ela aprova um controle ruim.

<details>
<summary>Resposta 2</summary>

Um controle que cai 100 vezes menos na cena mais difícil e 60 vezes mais no plano ganha na soma. E você teria um robô que tropeça na sala. A regra por cena não deixa passar.

</details>

**3.** Uma rede idêntica ao rival enfrenta 14 comparações em cada uma de três sementes, todas independentes. Qual a chance de não perder nenhuma?

<details>
<summary>Resposta 3</summary>

0,975⁴² ≈ 35%. Na prática as comparações se parecem entre si, e a chance real é maior que isso.

</details>

**4.** Na sua próxima prova, você só tem tempo para 2.000 ensaios. Como dividiria entre as sete cenas?

<details>
<summary>Resposta 4</summary>

Mais robôs onde a validação deu dúvida, e poucos onde a diferença é enorme. No R180, a meia rampa se decidiu com 600 (3 quedas contra 52), e o degrau precisou de 1.800. Decida a divisão antes de rodar.

</details>

**Próximo:** [8.21 · RL offline: aprender com o que já está gravado](/rl/offline/)
