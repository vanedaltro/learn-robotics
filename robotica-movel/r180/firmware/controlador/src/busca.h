// O plano de menor custo com os torques dentro do limite do motor. Os dois MPCs terminam nesta conta:
//
//     ½ uᵀ H u + fᵀ u,  com cada |u| até o limite
#pragma once

#include <stdbool.h>

#include "mpc.h"

// u entra com um plano que já respeita o limite, e sai com o melhor. preso marca os torques que começam no limite.
// Devolve quantas voltas a busca precisou.
int busca_plano(const float H[MPC_PASSOS * MPC_PASSOS], const float f[MPC_PASSOS], float u[MPC_PASSOS],
                bool preso[MPC_PASSOS], float limite);
