---
title: "8.19 · R180 · Uma memória do ensaio inteiro"
description: "A rede errava um pouco em todo robô diferente do comum. A primeira ideia de todo mundo, inclusive a minha, é aumentar a rede. Quadrupliquei os neurônios e o erro caiu…"
---

A rede errava um pouco em todo robô diferente do comum. A primeira ideia de todo mundo, inclusive a minha, é aumentar a rede. Quadrupliquei os neurônios de cada camada, e o erro caiu 0,2%. Faltava o quê, então?

Faltava **informação**. O atraso e o atrito daquele robô não mudam do começo ao fim do ensaio, e a rede só enxergava o último segundo. Este capítulo dá a ela uma memória que dura o ensaio todo. Depois solta o PPO em cima, preso por uma âncora. Tudo é simulação.

**Antes de começar:** [Redes neurais](/rl/redes-neurais/), [PPO por dentro](/rl/ppo/), [R180 · Memória, currículo e professor](/rl/memoria-e-curriculo/) e [R180 · O professor também erra](/rl/professor-que-erra/).

## É pequena ou é cega?

Antes de mexer, meça. Oito redes aprenderam do zero a copiar o mesmo professor, com os mesmos 1.500 ensaios. A prova foi em outros 400:

| Rede | Pesos | Erro ao copiar, contra a atual | Intervalo de 95% |
| --- | --- | --- | --- |
| 2 camadas de 64 | 23 mil | +3,2% | +2,0 a +4,6 |
| 2 de 128 | 55 mil | +1,6% | +0,5 a +2,9 |
| **2 de 256, a atual** | 143 mil | 0 | |
| 2 de 512 | 417 mil | −0,3% | −1,2 a +0,7 |
| 2 de 1024 | 1,36 milhão | −0,2% | −1,0 a +0,7 |
| 3 de 256 | 209 mil | −0,5% | −1,3 a +0,4 |
| 2 de 256, **sabendo os defeitos do robô** | 145 mil | **−9,0%** | −11,9 a −6,1 |

As maiores empatam: o zero está dentro do intervalo. A última linha tem quase o mesmo tamanho da atual e ganha de todas. Ela recebeu num bilhete oito números: força do motor, atraso, atrito, massa e companhia.

:::note

Teste barato que evita semana perdida: **entregue a resposta de bandeja**. Se nem assim a rede melhora, o problema é outro. Se melhora muito, você descobriu o que falta ela saber.

:::

No robô real, ninguém entrega o bilhete. Mas dá para deduzir. O robô mandou 10 mN·m e só reagiu 20 ms depois: aí está o atraso. A pista passa uma vez, e a rede precisa **guardar**.

## Uma caixinha que decide o que guardar

A janela de passado guarda tudo por um segundo e esquece tudo depois. A memória que queremos faz o contrário: guarda pouco, e por quanto tempo for útil. É uma lista curta de números, $h$, que a rede atualiza a cada passo:

$$
h\leftarrow z\,h+(1-z)\,\tilde h
$$

$\tilde h$ é a novidade, calculada a partir da entrada e da própria memória. E $z$, entre 0 e 1, é a **porta**: perto de 1, mantém o que sabia; perto de 0, troca pela novidade. O pulo do gato é que $z$ também sai de uma conta com pesos treinados. A rede **aprende quando vale a pena anotar**.

**Na mão.** A memória guarda 0,50, a novidade é 1,00 e a porta está em 0,9. Fica $0{,}9\times0{,}50+0{,}1\times1{,}00=0{,}55$. Andou só um pouco.

E quanto dura uma lembrança? A cada passo sobra a fração $z$. Com $z=0{,}9$, metade some em $\ln0{,}5/\ln0{,}9\approx6{,}6$ passos. Com $z=0{,}99$, em 69. No R180 a memória anda a cada 32 ms, e 69 passos são 2,2 s.

Isso é uma **GRU** (*gated recurrent unit*, unidade recorrente com portas). Falta uma peça: uma segunda porta, que decide quanto da memória velha entra na conta da novidade. As duas saem de sigmoides, e tudo se treina com o mesmo gradiente de sempre, só que através do tempo.

## Dezesseis números contra 512 neurônios

Vamos ao carrinho $\dot v=k\,u$, em que cada um tem o seu $k$ e ninguém conta qual. A velocidade medida tem ruído. Duas redes comuns veem os últimos 0,4 s. A terceira é uma GRU com 16 números de memória. O serviço das três é dizer $k$. O treino leva uns 30 segundos:

```python
import torch
torch.manual_seed(0)
H, PASSOS, RUIDO = 0.02, 150, 0.02                    # s, 4 s de ensaio, m/s de ruído

def ensaios(n):
    """Carrinhos v' = k·u, cada um com o seu k. O aluno vê o comando e o quanto a velocidade medida mudou."""
    k = 0.5 * 4 ** torch.rand(n, 1)                   # de 0,5 a 2
    u = torch.nn.functional.interpolate(2 * torch.randn(n, 1, 16), PASSOS, mode="linear")[:, 0]
    v = torch.cat([torch.zeros(n, 1), torch.cumsum(k * u * H, 1)], 1) + RUIDO * torch.randn(n, PASSOS + 1)
    return torch.stack([u / 2, v.diff() / 0.05], 2), torch.log2(k)

class Memoria(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.gru, self.sai = torch.nn.GRU(2, 16, batch_first=True), torch.nn.Linear(16, 1)
    def forward(self, x):
        return self.sai(self.gru(x)[0])[..., 0]       # um palpite por passo

class Janela(torch.nn.Module):
    """Uma rede comum, que só enxerga os últimos 20 passos (0,4 s)."""
    def __init__(self, largura):
        super().__init__()
        self.rede = torch.nn.Sequential(torch.nn.Linear(40, largura), torch.nn.ReLU(), torch.nn.Linear(largura, 1))
    def forward(self, x):
        x = torch.cat([torch.zeros(len(x), 19, 2), x], 1)
        return self.rede(x.unfold(1, 20, 1).flatten(2))[..., 0]

def treinar(rede, voltas=500):
    passo = torch.optim.Adam(rede.parameters(), 5e-3)
    for i in range(voltas):
        for grupo in passo.param_groups:
            grupo["lr"] = 5e-3 * (1 - i / voltas)
        x, y = ensaios(64)
        perda = ((rede(x) - y) ** 2).mean()
        passo.zero_grad(); perda.backward(); passo.step()
    return rede

redes = {"janela, 128 neurônios": Janela(128), "janela, 512 neurônios": Janela(512), "memória, 16 números": Memoria()}
for r in redes.values(): treinar(r)
torch.manual_seed(1)
x, y = ensaios(2000)
print("palpite de k errado por        0,4 s    1 s    2 s    3 s")
for nome, rede in redes.items():
    with torch.no_grad():
        erro = (rede(x) - y).abs().mean(0)
    print(f"{nome:27}" + "".join(f"{100 * (2 ** erro[int(t / H) - 1] - 1):6.0f}%" for t in (0.4, 1, 2, 3)))
```

```text
palpite de k errado por        0,4 s    1 s    2 s    3 s
janela, 128 neurônios          11%    10%    11%    11%
janela, 512 neurônios           8%     8%     8%     9%
memória, 16 números             7%     4%     4%     4%
```

Com 0,4 s de ensaio, elas estão perto: ninguém viu mais que aquilo. Depois a memória segue juntando pista, e a janela fica no mesmo lugar para sempre. Quadruplicar os neurônios ajudou um pouco. Lembrar ajudou mais, com uma rede bem menor.

Veja a memória trabalhar. A rede da cena é a que saiu deste programa:

<cena-3d nome="memoria-que-descobre"></cena-3d>

Repare no botão. Quando o motor muda no meio, ela leva uns 2 segundos para acreditar. Memória longa é isso: firme contra o ruído e lerda para mudança de verdade.

## No R180

A receita teve três partes:

1. **Uma GRU de 64 números**, atualizada a cada quatro decisões, ou 32 ms. Ela recebe as mesmas 296 entradas da rede.
2. **Duas lições ao mesmo tempo.** Ela treina para ajudar a copiar o professor **e** para dizer os defeitos do robô. No simulador a gente sabe a resposta, então pode cobrar.
3. **Depois, congela.** Os 64 números viram entradas da rede de 2 × 256, e o resto do treino não mexe mais na memória.

A segunda lição valeu a pena. Em 400 robôs novos:

| O que a rede recebe | Erro ao copiar, contra a atual | Intervalo de 95% |
| --- | --- | --- |
| os defeitos verdadeiros | −8,7% | −11,2 a −6,4 |
| a memória | −9,5% | −12,2 a −6,9 |
| **a memória que também estima os defeitos** | **−12,5%** | −16,3 a −9,0 |

A memória empata com o bilhete, e com a segunda lição passa dele. Faz sentido: o bilhete diz como é o robô, e a memória também conta o que **aconteceu** com ele.

O que ela descobre depois de 2 s? O $R^2$ diz quanto da variação ela explica, de 0 (chute) a 1 (na mosca):

| Defeito | $R^2$ |
| --- | --- |
| atraso, diferença entre as rodas | perto de 0,8 |
| força do motor, atrito, centro de massa para a frente | cerca de 0,45 |
| massa, altura do centro de massa | não descobre |

E tudo bem não descobrir a massa. O teste mede a cópia, e para ela o que ficou de fora fez pouca falta.

**Agora, o balde de água fria.** Nas quedas, a rede com memória **empatou** com a anterior: 171 robôs caíram só com ela e 156 só com a antiga (p = 0,44). O ganho foi na posição, de 2,3 a 4,4 mm. Copiar melhor em média não é cair menos. As quedas só caíram depois, com os [consertos no professor](/rl/professor-que-erra/).

## O PPO com uma âncora

A imitação deixa a rede perto do professor. O PPO tenta melhorar dali, com a nota de verdade. No R180 ele tinha um hábito irritante: em cinco de seis treinos, a primeira versão avaliada já era **pior** que a inicial.

Dá para entender. No começo o crítico não sabe nada, a nota é barulhenta, e cada passo leva a rede para um lado meio ao acaso. A imitação custou milhões de exemplos, e o PPO joga parte fora antes de aprender qualquer coisa.

A **âncora** cobra pedágio de quem se afasta. Ao objetivo do [PPO](/rl/ppo/), some um custo pela distância até a rede inicial, $\pi_0$. Com o mesmo ruído $\sigma$ nas duas, a KL entre elas é só

$$
\text{custo}=\beta\,\frac{(\mu-\mu_0)^2}{2\sigma^2}
$$

**Na mão.** A rede nova pede 0,1 a mais que a inicial, com ruído de 0,1. A distância é $0{,}1^2/(2\times0{,}1^2)=0{,}5$. Com $\beta=0{,}05$, custa 0,025 por decisão. Se a mudança render mais que isso em nota, vale a pena. Se for só barulho, não vale.

O $\beta$ começa em 0,05 e cai até um décimo disso. Primeiro ela não estraga o que sabe. Depois pode mudar. É prima da [coleira do TD3+BC](/rl/offline/), que prende a rede ao caderno.

Este programa faz um gradiente de política com pouquíssimos ensaios por passo e tombos que não são culpa de ninguém. A imitação já começa perto do melhor:

```python
import numpy as np

N = 30                                             # pesos da "rede"
sorte = np.random.default_rng(0)
melhor = sorte.normal(0, 1, N)
imitacao = melhor + sorte.normal(0, 0.08, N)       # a imitação já chega perto

def erro(w):
    return np.sum((w - melhor)**2)                 # quanto a ação erra, em média

def reforco(ancora, passo=0.02, voltas=400, ensaios=8, sigma=0.3, semente=0):
    """Gradiente de política com tombos raros no meio da nota. A âncora puxa de volta à imitação."""
    rng = np.random.default_rng(semente)
    w = imitacao.copy()
    for _ in range(voltas):
        x = rng.normal(0, 1, (ensaios, N))
        ruido = sigma * rng.normal(0, 1, ensaios)
        desvio = x @ (w - melhor) + ruido
        nota = -desvio**2 - 5.0 * (rng.random(ensaios) < 0.05)            # 5% caem por puro azar
        vantagem = (nota - nota.mean()) / nota.std()
        subida = (vantagem * ruido / sigma**2) @ x / ensaios              # aumenta a chance do que deu certo
        w = w + passo * (subida - ancora * (w - imitacao) / sigma**2)
    return erro(w)

print(f"só a imitação: erro {erro(imitacao):.3f}")
for ancora in (0, 0.1, 0.3, 3):
    provas = [reforco(ancora, semente=s) for s in range(10)]
    print(f"âncora {ancora:5}: erro {np.mean(provas):.3f}   melhorou em {sum(p < erro(imitacao) for p in provas)} de 10 treinos")
```

```text
só a imitação: erro 0.183
âncora     0: erro 0.169   melhorou em 6 de 10 treinos
âncora   0.1: erro 0.129   melhorou em 7 de 10 treinos
âncora   0.3: erro 0.124   melhorou em 9 de 10 treinos
âncora     3: erro 0.175   melhorou em 6 de 10 treinos
```

![Erro final em dez treinos para cada força da âncora](/midia/r180-ancora.png)

_Cada ponto é um treino. Leonardo Araujo dos Santos, CC BY 4.0._

Sem âncora, quatro em dez treinos pioram o que receberam. Com uma forte demais, a rede mal sai do lugar. No meio, nove em dez melhoram. **A âncora não ensina nada**: ela só segura o que já era bom enquanto o barulho passa. Com 64 ensaios por passo em vez de 8, ela seria só atraso de vida.

### E valeu?

Com a imitação do professor antigo, o PPO com âncora foi de 257 para 229 quedas em 2.100 ensaios (p = 0,0001). Um ganho pequeno, mas de verdade.

Com a imitação do professor **novo**, a melhora clara foi só de 0,2 a 1,5 mm na posição. Nas quedas, empate. Também dei ao crítico um treino melhor. Ele passou a explicar 31% da nota, contra 15% antes, e as quedas não mudaram.

O placar honesto deste projeto: **a maior parte veio de um professor bom, copiado direito**. O PPO deu o acabamento. Quem diz que o robô "aprendeu sozinho com reforço" está pulando a parte principal.

:::caution

Uma vez o PPO piorou tudo, e a culpa era minha: o ambiente de treino tinha copiado o limite de torque antigo. A rede pedia 35 mN·m e o treino cortava em 25. Antes de culpar o algoritmo, rode a rede **inicial** no ambiente de treino e confira se ela tira a mesma nota da prova.

:::

## Onde isso falha

A memória parte do princípio de que o robô é o mesmo até o fim. Se a bateria cai no meio, ela demora a notar. Ela também começa cada ensaio sem saber nada: nos primeiros instantes, vale o que a rede faria sem ela.

E parado não se aprende. Se o robô não se mexe, $u$ e a resposta são quase zero, e não há pista de $k$. Por fim, a memória custa conta no chip: 1,9 ms a cada quatro decisões. No [ESP32](/robo-real/esp32/), essa conta foi fatiada entre as quatro.

## Mude e preveja

No primeiro programa, troque `RUIDO` por 0,002, dez vezes menos. A memória ainda ganha da janela?

<details>

<summary>O que aparece</summary>

Ganha, e ganha de mais longe em proporção: 2% contra 6%. Com menos ruído, dava para esperar que 0,4 s bastassem. Não bastam para esta janela: ela tem de aprender uma divisão, a resposta pelo comando, com 40 entradas soltas. A memória treinou a mesma conta passo a passo. Repare que nem todo ganho dela é "lembrar mais tempo": já em 0,4 s ela erra a metade.

</details>

## Treino rápido

1. A rede com o dobro de neurônios erra 0,3% menos, com intervalo de −1,2 a +0,7. Ajudou?
2. A porta está em 1. O que acontece com a memória?
3. Memória 0,20, novidade 1,00 e porta 0,75. Quanto fica?
4. Por que congelar a memória antes do PPO?
5. A âncora está forte demais. Qual é o sintoma?

<details>
<summary>Respostas do treino</summary>

1. Não dá para dizer. O zero está no intervalo
2. Nada. Ela guarda tudo e ignora a novidade
3. 0,75 × 0,20 + 0,25 × 1,00 = 0,40
4. Porque aí ela vira só mais 64 entradas, e o PPO não precisa aprender através do tempo
5. A rede termina igual à inicial

</details>

## Exercícios

**1.** Com a memória andando a cada 32 ms, que porta faz metade da lembrança durar 1 s?

<details>
<summary>Resposta 1</summary>

1 s são 31,25 passos. z = 0,5^(1/31,25) = 0,978.

</details>

**2.** Quantos pesos tem uma GRU com 2 entradas e 16 números de memória, no PyTorch, que usa dois vieses?

<details>
<summary>Resposta 2</summary>

São três contas do mesmo formato: duas portas e a novidade. Cada uma tem 16 × 2 + 16 × 16 + 16 + 16 = 320 números. No total, 960. A janela de 512 neurônios tem 40 × 512 + 512 + 512 + 1 = 21.505.

</details>

**3.** A ação da rede nova difere 0,3 da inicial, com ruído 0,2 e β = 0,05. Quanto ela paga por decisão? E quando β chega a um décimo?

<details>
<summary>Resposta 3</summary>

0,3²/(2 × 0,2²) = 1,125. Vezes 0,05, dá 0,056. No fim do treino, 0,0056.

</details>

**4.** Você entrega os defeitos verdadeiros à rede e o erro não muda. O que conclui, e o que faria depois?

<details>
<summary>Resposta 4</summary>

Que a cópia não melhora por saber esses defeitos, então uma memória treinada para estimá-los provavelmente também não ajudaria. O próximo suspeito é o professor, ou uma cena rara escondida na média, como no [8.18](/rl/professor-que-erra/).

</details>

**Próximo:** [8.20 · R180 · A prova final](/rl/prova-final/)
