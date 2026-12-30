---
title: "8.18 · R180 · O professor também erra"
description: "O professor da rede sabia a massa, o atrito e o atraso de cada robô. E caía três vezes mais que o LQR no degrau. A rede copiava tudo com capricho, inclusive os tombos…"
---

O professor da rede sabia a massa, o atrito e o atraso de cada robô. E caía três vezes mais que o LQR no degrau: 19 contra 6, em 200 robôs. A rede copiava tudo com capricho, inclusive os tombos. Mexi no PPO três vezes, e o defeito estava na sala dos professores.

Este capítulo é sobre achar o culpado: como descobrir **quem** erra, o professor ou a cópia, e **em que pedaço** do caminho. São as duas perguntas que mais melhoraram a rede do R180. Tudo é simulação.

**Antes de começar:** [R180 · O robô que não obedece](/rl/robo-realista/), [R180 · O acelerômetro e o professor](/rl/acelerometro-e-professor/) e [Estatística: ele é melhor mesmo?](/matematica/estatistica/).

## Prove o professor antes da aula

O professor antigo era um [MPC](/controle/mpc/) que conhecia o robô sorteado. Saber tudo parecia garantia, e ninguém pediu o boletim dele. Quando pedi, em 100 robôs por cena:

| Quedas em 100 | LQR | Professor antigo | Professor novo |
| --- | --- | --- | --- |
| rampa | 1 | 3 | 2 |
| lombada | 10 | 16 | 10 |
| degrau | 4 | 12 | 5 |
| meia rampa | 7 | 9 | 1 |
| empurrão de lado | 1 | 3 | 3 |
| plano | 0 | 0 | 0 |
| obstáculos 50% maiores | 19 | 21 | 12 |
| **total** | **42** | **64** | **33** |

O professor novo é mais simples: um LQR que conhece o robô, prevê onde ele vai estar [quando o torque chegar](/controle/amostragem-e-atraso/#contar-com-o-que-já-está-a-caminho) e compensa o que o firmware não compensa.

Só trocar o professor já levou a imitação a 40, 37 e 39 quedas nas três sementes, contra 48 do LQR, em outros 700 ensaios. Foi a primeira vez que a cópia caiu menos que ele nas três. Ainda cabia no acaso (p = 0,10), mas eu parei de procurar no lugar errado.

:::note

Regra que ficou: antes de cada treino, o professor faz a mesma prova que a rede vai fazer. Se ele perde de um clássico em alguma cena, a rede também vai perder.

:::

## O professor é bom, e a cópia cai. Onde?

Na primeira prova final, o quadro mudou. No degrau, em 1.800 robôs, o professor caiu 50 vezes, o LQR 85 e a imitação **133**. Agora o professor era ótimo, e o aluno é que não aprendia. Mas aprendia mal **o quê**?

O erro médio da cópia não ajuda: ele é pequeno, e as quedas são raras. A ideia que funcionou é de mecânico: **troque uma peça por vez**. Deixe a rede dirigir, e em um trecho só entregue o volante ao professor. Se as quedas somem, o defeito mora ali.

Na lombada com piso escorregadio, 837 travessias para cada linha:

| Trecho com o torque do professor | Quedas |
| --- | --- |
| nenhum | 319 |
| antes da lombada, até 0,30 m | 329 |
| **só a subida, de 0,36 a 0,46 m** | **273** |
| de 0,46 a 0,76 m | 323 |
| de 0,76 m até o fim | 311 |
| o percurso inteiro | 279 |

Dez centímetros valem o percurso inteiro. O resto da viagem a rede já fazia tão bem quanto o professor.

Faça a sua oficina. Os carrinhos têm motores diferentes, e você escolhe onde o professor assume:

<cena-3d nome="quem-dirige-o-trecho"></cena-3d>

## Uma questão em quarenta

Por que logo ali? Porque a subida é curta. Ela era 2,6% dos exemplos da aula. O treino minimiza o erro **médio**, e quem é 2,6% da média pode ir muito mal sem ninguém notar.

O conserto é repetir a lição. **Na mão:** com cada exemplo da subida entrando 10 vezes, ela passa a pesar

$$
\frac{0{,}026\times10}{0{,}026\times10+0{,}974}=21\%
$$

O programa junta as duas ideias. O aluno é um ajuste de mínimos quadrados com pouca vista: 30 manchas largas para 4 m de pista. Ele não consegue acertar tudo, então precisa escolher onde errar.

```python
import numpy as np

INICIO, FIM, PISTA = 0.36, 0.46, 4.0              # m: a subida da lombada em 4 m de pista
V, H = 0.25, 0.008                                # m/s pedidos, s entre decisões

def ladeira(x):
    """Quanto a gravidade freia, em m/s²: uma subida curta de 16 mm."""
    dentro = (x > INICIO) & (x < FIM)
    return 9.81 * 0.016 * np.pi / 0.2 * np.sin(np.pi * (x - INICIO) / 0.1) * dentro

def professor(x, v):
    return ladeira(x) + 4 * (V - v)               # sabe onde está a subida e faz a força certa

def olhos(x, v):
    """O que o aluno enxerga: 30 manchas largas ao longo da pista e o erro de velocidade."""
    centros = np.linspace(0, PISTA, 30)
    return np.column_stack([np.exp(-0.5 * ((x[:, None] - centros) / 0.13)**2), V - v])

def estudar(x, v, repete=1):
    """Mínimos quadrados. Os exemplos da subida contam `repete` vezes."""
    peso = np.sqrt(np.where((x > INICIO) & (x < FIM), repete, 1.0))[:, None]
    F, u = olhos(x, v), professor(x, v)[:, None]
    return np.linalg.lstsq(np.vstack([peso * F, 1e-3 * np.eye(F.shape[1])]), np.vstack([peso * u, np.zeros((F.shape[1], 1))]), rcond=None)[0][:, 0]

def atravessar(aluno, trecho=(0, 0), robos=1000):
    """Fração que não passa. No trecho dado, quem dirige é o professor."""
    rng = np.random.default_rng(1)
    x, v = np.zeros(robos), np.full(robos, V)
    forca = rng.uniform(0.75, 1.1, robos)          # cada robô tem um motor
    parou = np.zeros(robos, bool)
    for _ in range(3000):
        u = olhos(x, v) @ aluno
        ajuda = (x >= trecho[0]) & (x < trecho[1])
        u = np.where(ajuda, professor(x, v), u)
        v = v + H * (forca * u - ladeira(x))
        parou |= v < 0                             # voltou para trás: conta como queda
        v = np.where(parou, 0, v)
        x = np.minimum(x + H * v, PISTA)
    return parou.sum()

rng = np.random.default_rng(0)
x, v = rng.uniform(0, PISTA, 20000), rng.normal(V, 0.05, 20000)
aluno = estudar(x, v)
erro = np.abs(olhos(x, v) @ aluno - professor(x, v))
na_subida = (x > INICIO) & (x < FIM)
print(f"a subida é {na_subida.mean():.1%} da aula. Erro médio: {erro.mean():.3f} m/s²; só na subida: {erro[na_subida].mean():.3f}")
for trecho in ((0, 0), (0, 0.30), (0.36, 0.46), (0.46, 4.0), (0, 4.0)):
  print(f"professor de {trecho[0]:.2f} a {trecho[1]:.2f} m: {atravessar(aluno, trecho):4} quedas em 1000")
for repete in (1, 3, 10):
  novo = estudar(x, v, repete)
  fora = np.abs(olhos(x, v) @ novo - professor(x, v))[~na_subida].mean()
  print(f"subida repetida {repete:3} vezes: {atravessar(novo):4} quedas   erro no resto da pista {fora:.3f} m/s²")
```

```text
a subida é 2.3% da aula. Erro médio: 0.059 m/s²; só na subida: 0.706
professor de 0.00 a 0.00 m:  527 quedas em 1000
professor de 0.00 a 0.30 m:  504 quedas em 1000
professor de 0.36 a 0.46 m:    0 quedas em 1000
professor de 0.46 a 4.00 m:  527 quedas em 1000
professor de 0.00 a 4.00 m:    0 quedas em 1000
subida repetida   1 vezes:  527 quedas   erro no resto da pista 0.044 m/s²
subida repetida   3 vezes:    0 quedas   erro no resto da pista 0.059 m/s²
subida repetida  10 vezes:    0 quedas   erro no resto da pista 0.076 m/s²
```

O erro médio de 0,059 parece ótimo, e metade dos carrinhos não passa. Entregar ao professor só os 10 cm da subida resolve tudo. Entregar os outros 3,5 m não muda nada.

![Força do professor e das duas cópias na subida](/midia/r180-copia-na-subida.png)

_No meio da subida, a cópia comum faz menos da metade da força do professor. A que repetiu a lição chega mais perto e erra mais em volta. Leonardo Araujo dos Santos, CC BY 4.0._

E repetir três vezes já conserta, sem dado novo. O preço está na última coluna: o erro no resto da pista sobe. Repetir é dizer **o que importa**, e isso sempre tira peso de outro lugar.

No R180, com a subida 10 vezes, a imitação foi de 414 para 317 quedas em 3.600 (p < 0,0001).

## Quatro defeitos que eu ensinei

Cada um apareceu trocando uma peça por vez. E cada conserto foi no professor, não na rede:

| O que a rede fazia | De onde vinha | O conserto |
| --- | --- | --- |
| caía na beirada do degrau | o torque do professor naquele trecho | ali, ele vem de um [MPC não linear](/controle/mpc-nao-linear/): de 169 para 94 quedas em 3.600 |
| insistia com a roda patinando | o professor mudava de regra conforme o atrito, e a rede não vê o atrito | uma regra só, para qualquer piso |
| corrigia pouco a posição nos robôs lentos | o professor usava a velocidade real, e a rede só tem a medida | 15% da velocidade do professor vem dos sensores |
| caía subindo a rampa | a previsão do professor não sabia que havia rampa e via 177 mm/s que não existiam | contar a rampa na previsão e corrigir metade da posição na subida: de 18 para 10 quedas em 583 |

Os dois do meio têm a mesma moral: **professor não pode decidir com base no que o aluno não enxerga**. Se a mesma cena, vista pelos olhos do aluno, tem duas respostas certas, ele aprende a média das duas. E a média pode ser a única resposta errada. O outro conserto é ajudar o aluno a enxergar mais, assunto do [próximo capítulo](/rl/memoria-do-ensaio/).

## Conserto que quebra outra coisa

Nem todo conserto saiu barato. O professor mais firme na posição deixou a rede 4 mm mais precisa e menos tolerante: 165 robôs caíram só com a nova, contra 110 só com a antiga (p = 0,001). O NMPC resolveu o degrau, e a lombada piorou em duas das três sementes.

O que me salvou foi método, e não talento:

1. **Um conserto por treino.** Dois juntos, e você não sabe qual foi.
2. **Todas as cenas de novo, sempre**, inclusive as que já estavam boas.
3. **Três sementes.** Uma que melhora pode ser sorte.
4. **Robôs novos para dar a nota.** Os que serviram para escolher o conserto não valem.

## Onde isso falha

Trocar uma peça por vez acha culpados que agem sozinhos. Se a queda vem da combinação de dois trechos, cada troca isolada parece inocente. E ela só existe onde o professor também roda, ou seja, no simulador.

O professor também é um teto. A rede raramente passa muito dele, e nas cenas em que ele perde, ela perde junto. Passar do teto é trabalho para o PPO.

## Mude e preveja

No programa, repita a subida 100 vezes (`estudar(x, v, 100)`). Mais ainda é melhor?

<details>

<summary>O que aparece</summary>

Param os 1000. O aluno ficou tão preocupado com a subida que faz qualquer coisa em volta dela: logo antes e logo depois, ele freia quando não devia. Com 50 vezes, ainda passam todos. O exagero não avisa antes.

</details>

## Treino rápido

1. O professor cai 50 vezes, a cópia 133 e o LQR 85. Quem você conserta?
2. O professor cai 64 vezes, a cópia 66 e o LQR 42. E agora?
3. Uma cena é 1% dos exemplos. Repetida 10 vezes, quanto ela pesa?
4. O professor usa o atrito do piso, que o aluno não mede. Qual o risco?
5. O erro médio de imitação caiu pela metade. A rede cai menos?

<details>
<summary>Respostas do treino</summary>

1. A cópia. O professor já é bom
2. O professor. A cópia está fiel
3. 0,10/(0,10 + 0,99) = 9%
4. A mesma cena ter duas respostas, e o aluno aprender a média
5. Não dá para saber. A queda pode morar nos poucos exemplos que a média esconde

</details>

## Exercícios

**1.** A subida é 2,6% da aula. Quantas vezes repetir para ela pesar metade?

<details>
<summary>Resposta 1</summary>

Queremos 0,026 n = 0,974, então n = 37,5. Umas 37 ou 38 vezes. Metade da aula para 10 cm de caminho: provavelmente é exagero.

</details>

**2.** Trocando trechos, você acha 319 quedas sem ajuda, 273 com o professor na subida e 311 com ele depois de 0,76 m. As 8 quedas a menos no segundo caso provam alguma coisa?

<details>
<summary>Resposta 2</summary>

Sozinhas, não. Falta saber quantos robôs só um dos dois perdeu. Se foram, por exemplo, 40 contra 32, o teste do sinal dá p ≈ 0,4. Já as 46 da subida são quase tantas quanto as 40 do percurso inteiro, e é essa comparação que aponta o lugar.

</details>

**3.** O professor desvia da pedra pela esquerda ou pela direita, conforme um sorteio que o aluno não vê. O que o aluno aprende com mínimos quadrados?

<details>
<summary>Resposta 3</summary>

A média das duas respostas: seguir reto e bater. O conserto é o professor escolher o lado por algo que o aluno vê, como o lado em que ele já está.

</details>

**4.** Por que comparar o professor com o LQR nas **sete** cenas, e não só na que está dando problema?

<details>
<summary>Resposta 4</summary>

Porque o próximo problema já está lá. No R180, cada conserto expôs a cena seguinte, e duas vezes piorou uma que estava boa. A nota só da cena doente não mostra isso.

</details>

**Próximo:** [8.19 · R180 · Uma memória do ensaio inteiro](/rl/memoria-do-ensaio/)
