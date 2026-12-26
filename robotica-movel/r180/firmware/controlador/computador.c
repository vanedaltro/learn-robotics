// O mesmo controlador compilado para o computador. Serve para testar sem placa: veja sim/placa.py.
#include <string.h>
#include <time.h>

#include "src/rede_dados.h"
#include "src/sessao.h"

static uint32_t adianta;

static uint32_t relogio_us(void) {
    struct timespec agora;
    clock_gettime(CLOCK_MONOTONIC, &agora);
    return (uint32_t)(agora.tv_sec * 1000000LL + agora.tv_nsec / 1000) + adianta;
}

static Sessao sessao = {.rede = {PESOS1, PESOS2}, .relogio_us = relogio_us};
static Receptor receptor;

// Recebe os bytes que iriam para a placa e devolve os que ela mandaria de volta.
size_t computador_atende(const uint8_t *bytes, size_t quantos, uint8_t quadro[QUADRO_MAX]) {
    size_t tamanho = 0;
    for (size_t i = 0; i < quantos; i++)
        if (protocolo_recebe(&receptor, bytes[i])) tamanho = sessao_atende(&sessao, &receptor.mensagem, quadro);
    return tamanho;
}

// As 296 entradas da última decisão, para comparar com o Python.
void computador_entrada(float entrada[CONTROLE_ENTRADAS]) { controle_entrada(&sessao.controle, entrada); }

// O que saiu dos neurônios na última decisão da rede.
void computador_neuronios(float primeira[OCULTA], float segunda[OCULTA]) {
    rede_neuronios(0, primeira);
    rede_neuronios(1, segunda);
}

// A conta do clássico na última decisão: estado (4), soma (1) e parcelas (5) do LQR e do MPC; velocidade pedida, inclinação
// proporcional, integral e pedida, estado (4) e parcelas (2) do PID.
void computador_classico(float conta[10]) {
    const Classicos *k = &sessao.classicos;
    if (sessao.saida.controlador != CONTROLADOR_PID) {
        memcpy(conta, k->estado, sizeof k->estado);
        conta[4] = k->soma;
        memcpy(conta + 5, k->parcelas, sizeof k->parcelas);
    } else {
        memcpy(conta, (float[]){k->quer, k->proporcional, k->integral, k->alvo}, 4 * sizeof(float));
        memcpy(conta + 4, k->estado, sizeof k->estado);
        memcpy(conta + 8, k->parcelas, 2 * sizeof(float));
    }
}

// O plano do MPC na última decisão: torque do plano, torque da soma e voltas da busca; depois, para cada passo, o torque,
// a velocidade pedida e o estado previsto (4).
void computador_mpc(float resumo[3], float passos[MPC_PASSOS][2 + MPC_ESTADOS]) {
    const Classicos *k = &sessao.classicos;
    float previsto[MPC_PASSOS][MPC_ESTADOS];
    mpc_preve(&k->mpc, k->estado, previsto);
    memcpy(resumo, (float[]){k->parcelas[0], k->parcelas[1], (float)k->mpc.voltas}, 3 * sizeof(float));
    for (int i = 0; i < MPC_PASSOS; i++) {
        passos[i][0] = k->mpc.torques[i];
        passos[i][1] = k->velocidades[i];
        memcpy(passos[i] + 2, previsto[i], sizeof previsto[i]);
    }
}

// Como se `us` microssegundos passassem sem mensagem. Devolve se a vigia desligou os motores.
bool computador_silencio(uint32_t us) {
    adianta += us;
    return sessao_vigia(&sessao);
}
