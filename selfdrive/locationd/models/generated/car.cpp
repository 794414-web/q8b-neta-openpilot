#include "car.h"

namespace {
#define DIM 9
#define EDIM 9
#define MEDIM 9
typedef void (*Hfun)(double *, double *, double *);

double mass;

void set_mass(double x){ mass = x;}

double rotational_inertia;

void set_rotational_inertia(double x){ rotational_inertia = x;}

double center_to_front;

void set_center_to_front(double x){ center_to_front = x;}

double center_to_rear;

void set_center_to_rear(double x){ center_to_rear = x;}

double stiffness_front;

void set_stiffness_front(double x){ stiffness_front = x;}

double stiffness_rear;

void set_stiffness_rear(double x){ stiffness_rear = x;}
const static double MAHA_THRESH_25 = 3.8414588206941227;
const static double MAHA_THRESH_24 = 5.991464547107981;
const static double MAHA_THRESH_30 = 3.8414588206941227;
const static double MAHA_THRESH_26 = 3.8414588206941227;
const static double MAHA_THRESH_27 = 3.8414588206941227;
const static double MAHA_THRESH_29 = 3.8414588206941227;
const static double MAHA_THRESH_28 = 3.8414588206941227;
const static double MAHA_THRESH_31 = 3.8414588206941227;

/******************************************************************************
 *                      Code generated with SymPy 1.13.3                      *
 *                                                                            *
 *              See http://www.sympy.org/ for more information.               *
 *                                                                            *
 *                         This file is part of 'ekf'                         *
 ******************************************************************************/
void err_fun(double *nom_x, double *delta_x, double *out_7742373539229372238) {
   out_7742373539229372238[0] = delta_x[0] + nom_x[0];
   out_7742373539229372238[1] = delta_x[1] + nom_x[1];
   out_7742373539229372238[2] = delta_x[2] + nom_x[2];
   out_7742373539229372238[3] = delta_x[3] + nom_x[3];
   out_7742373539229372238[4] = delta_x[4] + nom_x[4];
   out_7742373539229372238[5] = delta_x[5] + nom_x[5];
   out_7742373539229372238[6] = delta_x[6] + nom_x[6];
   out_7742373539229372238[7] = delta_x[7] + nom_x[7];
   out_7742373539229372238[8] = delta_x[8] + nom_x[8];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_2855420627269255561) {
   out_2855420627269255561[0] = -nom_x[0] + true_x[0];
   out_2855420627269255561[1] = -nom_x[1] + true_x[1];
   out_2855420627269255561[2] = -nom_x[2] + true_x[2];
   out_2855420627269255561[3] = -nom_x[3] + true_x[3];
   out_2855420627269255561[4] = -nom_x[4] + true_x[4];
   out_2855420627269255561[5] = -nom_x[5] + true_x[5];
   out_2855420627269255561[6] = -nom_x[6] + true_x[6];
   out_2855420627269255561[7] = -nom_x[7] + true_x[7];
   out_2855420627269255561[8] = -nom_x[8] + true_x[8];
}
void H_mod_fun(double *state, double *out_1622636268750823272) {
   out_1622636268750823272[0] = 1.0;
   out_1622636268750823272[1] = 0.0;
   out_1622636268750823272[2] = 0.0;
   out_1622636268750823272[3] = 0.0;
   out_1622636268750823272[4] = 0.0;
   out_1622636268750823272[5] = 0.0;
   out_1622636268750823272[6] = 0.0;
   out_1622636268750823272[7] = 0.0;
   out_1622636268750823272[8] = 0.0;
   out_1622636268750823272[9] = 0.0;
   out_1622636268750823272[10] = 1.0;
   out_1622636268750823272[11] = 0.0;
   out_1622636268750823272[12] = 0.0;
   out_1622636268750823272[13] = 0.0;
   out_1622636268750823272[14] = 0.0;
   out_1622636268750823272[15] = 0.0;
   out_1622636268750823272[16] = 0.0;
   out_1622636268750823272[17] = 0.0;
   out_1622636268750823272[18] = 0.0;
   out_1622636268750823272[19] = 0.0;
   out_1622636268750823272[20] = 1.0;
   out_1622636268750823272[21] = 0.0;
   out_1622636268750823272[22] = 0.0;
   out_1622636268750823272[23] = 0.0;
   out_1622636268750823272[24] = 0.0;
   out_1622636268750823272[25] = 0.0;
   out_1622636268750823272[26] = 0.0;
   out_1622636268750823272[27] = 0.0;
   out_1622636268750823272[28] = 0.0;
   out_1622636268750823272[29] = 0.0;
   out_1622636268750823272[30] = 1.0;
   out_1622636268750823272[31] = 0.0;
   out_1622636268750823272[32] = 0.0;
   out_1622636268750823272[33] = 0.0;
   out_1622636268750823272[34] = 0.0;
   out_1622636268750823272[35] = 0.0;
   out_1622636268750823272[36] = 0.0;
   out_1622636268750823272[37] = 0.0;
   out_1622636268750823272[38] = 0.0;
   out_1622636268750823272[39] = 0.0;
   out_1622636268750823272[40] = 1.0;
   out_1622636268750823272[41] = 0.0;
   out_1622636268750823272[42] = 0.0;
   out_1622636268750823272[43] = 0.0;
   out_1622636268750823272[44] = 0.0;
   out_1622636268750823272[45] = 0.0;
   out_1622636268750823272[46] = 0.0;
   out_1622636268750823272[47] = 0.0;
   out_1622636268750823272[48] = 0.0;
   out_1622636268750823272[49] = 0.0;
   out_1622636268750823272[50] = 1.0;
   out_1622636268750823272[51] = 0.0;
   out_1622636268750823272[52] = 0.0;
   out_1622636268750823272[53] = 0.0;
   out_1622636268750823272[54] = 0.0;
   out_1622636268750823272[55] = 0.0;
   out_1622636268750823272[56] = 0.0;
   out_1622636268750823272[57] = 0.0;
   out_1622636268750823272[58] = 0.0;
   out_1622636268750823272[59] = 0.0;
   out_1622636268750823272[60] = 1.0;
   out_1622636268750823272[61] = 0.0;
   out_1622636268750823272[62] = 0.0;
   out_1622636268750823272[63] = 0.0;
   out_1622636268750823272[64] = 0.0;
   out_1622636268750823272[65] = 0.0;
   out_1622636268750823272[66] = 0.0;
   out_1622636268750823272[67] = 0.0;
   out_1622636268750823272[68] = 0.0;
   out_1622636268750823272[69] = 0.0;
   out_1622636268750823272[70] = 1.0;
   out_1622636268750823272[71] = 0.0;
   out_1622636268750823272[72] = 0.0;
   out_1622636268750823272[73] = 0.0;
   out_1622636268750823272[74] = 0.0;
   out_1622636268750823272[75] = 0.0;
   out_1622636268750823272[76] = 0.0;
   out_1622636268750823272[77] = 0.0;
   out_1622636268750823272[78] = 0.0;
   out_1622636268750823272[79] = 0.0;
   out_1622636268750823272[80] = 1.0;
}
void f_fun(double *state, double dt, double *out_1938677022014171766) {
   out_1938677022014171766[0] = state[0];
   out_1938677022014171766[1] = state[1];
   out_1938677022014171766[2] = state[2];
   out_1938677022014171766[3] = state[3];
   out_1938677022014171766[4] = state[4];
   out_1938677022014171766[5] = dt*((-state[4] + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(mass*state[4]))*state[6] - 9.8100000000000005*state[8] + stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(mass*state[1]) + (-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/(mass*state[4])) + state[5];
   out_1938677022014171766[6] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*state[4])) + state[6];
   out_1938677022014171766[7] = state[7];
   out_1938677022014171766[8] = state[8];
}
void F_fun(double *state, double dt, double *out_3419676613218462446) {
   out_3419676613218462446[0] = 1;
   out_3419676613218462446[1] = 0;
   out_3419676613218462446[2] = 0;
   out_3419676613218462446[3] = 0;
   out_3419676613218462446[4] = 0;
   out_3419676613218462446[5] = 0;
   out_3419676613218462446[6] = 0;
   out_3419676613218462446[7] = 0;
   out_3419676613218462446[8] = 0;
   out_3419676613218462446[9] = 0;
   out_3419676613218462446[10] = 1;
   out_3419676613218462446[11] = 0;
   out_3419676613218462446[12] = 0;
   out_3419676613218462446[13] = 0;
   out_3419676613218462446[14] = 0;
   out_3419676613218462446[15] = 0;
   out_3419676613218462446[16] = 0;
   out_3419676613218462446[17] = 0;
   out_3419676613218462446[18] = 0;
   out_3419676613218462446[19] = 0;
   out_3419676613218462446[20] = 1;
   out_3419676613218462446[21] = 0;
   out_3419676613218462446[22] = 0;
   out_3419676613218462446[23] = 0;
   out_3419676613218462446[24] = 0;
   out_3419676613218462446[25] = 0;
   out_3419676613218462446[26] = 0;
   out_3419676613218462446[27] = 0;
   out_3419676613218462446[28] = 0;
   out_3419676613218462446[29] = 0;
   out_3419676613218462446[30] = 1;
   out_3419676613218462446[31] = 0;
   out_3419676613218462446[32] = 0;
   out_3419676613218462446[33] = 0;
   out_3419676613218462446[34] = 0;
   out_3419676613218462446[35] = 0;
   out_3419676613218462446[36] = 0;
   out_3419676613218462446[37] = 0;
   out_3419676613218462446[38] = 0;
   out_3419676613218462446[39] = 0;
   out_3419676613218462446[40] = 1;
   out_3419676613218462446[41] = 0;
   out_3419676613218462446[42] = 0;
   out_3419676613218462446[43] = 0;
   out_3419676613218462446[44] = 0;
   out_3419676613218462446[45] = dt*(stiffness_front*(-state[2] - state[3] + state[7])/(mass*state[1]) + (-stiffness_front - stiffness_rear)*state[5]/(mass*state[4]) + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[6]/(mass*state[4]));
   out_3419676613218462446[46] = -dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(mass*pow(state[1], 2));
   out_3419676613218462446[47] = -dt*stiffness_front*state[0]/(mass*state[1]);
   out_3419676613218462446[48] = -dt*stiffness_front*state[0]/(mass*state[1]);
   out_3419676613218462446[49] = dt*((-1 - (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(mass*pow(state[4], 2)))*state[6] - (-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/(mass*pow(state[4], 2)));
   out_3419676613218462446[50] = dt*(-stiffness_front*state[0] - stiffness_rear*state[0])/(mass*state[4]) + 1;
   out_3419676613218462446[51] = dt*(-state[4] + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(mass*state[4]));
   out_3419676613218462446[52] = dt*stiffness_front*state[0]/(mass*state[1]);
   out_3419676613218462446[53] = -9.8100000000000005*dt;
   out_3419676613218462446[54] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front - pow(center_to_rear, 2)*stiffness_rear)*state[6]/(rotational_inertia*state[4]));
   out_3419676613218462446[55] = -center_to_front*dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*pow(state[1], 2));
   out_3419676613218462446[56] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_3419676613218462446[57] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_3419676613218462446[58] = dt*(-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*pow(state[4], 2)) - (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*pow(state[4], 2)));
   out_3419676613218462446[59] = dt*(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(rotational_inertia*state[4]);
   out_3419676613218462446[60] = dt*(-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])/(rotational_inertia*state[4]) + 1;
   out_3419676613218462446[61] = center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_3419676613218462446[62] = 0;
   out_3419676613218462446[63] = 0;
   out_3419676613218462446[64] = 0;
   out_3419676613218462446[65] = 0;
   out_3419676613218462446[66] = 0;
   out_3419676613218462446[67] = 0;
   out_3419676613218462446[68] = 0;
   out_3419676613218462446[69] = 0;
   out_3419676613218462446[70] = 1;
   out_3419676613218462446[71] = 0;
   out_3419676613218462446[72] = 0;
   out_3419676613218462446[73] = 0;
   out_3419676613218462446[74] = 0;
   out_3419676613218462446[75] = 0;
   out_3419676613218462446[76] = 0;
   out_3419676613218462446[77] = 0;
   out_3419676613218462446[78] = 0;
   out_3419676613218462446[79] = 0;
   out_3419676613218462446[80] = 1;
}
void h_25(double *state, double *unused, double *out_4008499770212874506) {
   out_4008499770212874506[0] = state[6];
}
void H_25(double *state, double *unused, double *out_8902769771984868539) {
   out_8902769771984868539[0] = 0;
   out_8902769771984868539[1] = 0;
   out_8902769771984868539[2] = 0;
   out_8902769771984868539[3] = 0;
   out_8902769771984868539[4] = 0;
   out_8902769771984868539[5] = 0;
   out_8902769771984868539[6] = 1;
   out_8902769771984868539[7] = 0;
   out_8902769771984868539[8] = 0;
}
void h_24(double *state, double *unused, double *out_5646328677025742460) {
   out_5646328677025742460[0] = state[4];
   out_5646328677025742460[1] = state[5];
}
void H_24(double *state, double *unused, double *out_8703542517542638085) {
   out_8703542517542638085[0] = 0;
   out_8703542517542638085[1] = 0;
   out_8703542517542638085[2] = 0;
   out_8703542517542638085[3] = 0;
   out_8703542517542638085[4] = 1;
   out_8703542517542638085[5] = 0;
   out_8703542517542638085[6] = 0;
   out_8703542517542638085[7] = 0;
   out_8703542517542638085[8] = 0;
   out_8703542517542638085[9] = 0;
   out_8703542517542638085[10] = 0;
   out_8703542517542638085[11] = 0;
   out_8703542517542638085[12] = 0;
   out_8703542517542638085[13] = 0;
   out_8703542517542638085[14] = 1;
   out_8703542517542638085[15] = 0;
   out_8703542517542638085[16] = 0;
   out_8703542517542638085[17] = 0;
}
void h_30(double *state, double *unused, double *out_4165686438564003651) {
   out_4165686438564003651[0] = state[4];
}
void H_30(double *state, double *unused, double *out_6384436813477619912) {
   out_6384436813477619912[0] = 0;
   out_6384436813477619912[1] = 0;
   out_6384436813477619912[2] = 0;
   out_6384436813477619912[3] = 0;
   out_6384436813477619912[4] = 1;
   out_6384436813477619912[5] = 0;
   out_6384436813477619912[6] = 0;
   out_6384436813477619912[7] = 0;
   out_6384436813477619912[8] = 0;
}
void h_26(double *state, double *unused, double *out_4769002323240481168) {
   out_4769002323240481168[0] = state[7];
}
void H_26(double *state, double *unused, double *out_5802470982850626853) {
   out_5802470982850626853[0] = 0;
   out_5802470982850626853[1] = 0;
   out_5802470982850626853[2] = 0;
   out_5802470982850626853[3] = 0;
   out_5802470982850626853[4] = 0;
   out_5802470982850626853[5] = 0;
   out_5802470982850626853[6] = 0;
   out_5802470982850626853[7] = 1;
   out_5802470982850626853[8] = 0;
}
void h_27(double *state, double *unused, double *out_7045285821657207191) {
   out_7045285821657207191[0] = state[3];
}
void H_27(double *state, double *unused, double *out_8559200125278044823) {
   out_8559200125278044823[0] = 0;
   out_8559200125278044823[1] = 0;
   out_8559200125278044823[2] = 0;
   out_8559200125278044823[3] = 1;
   out_8559200125278044823[4] = 0;
   out_8559200125278044823[5] = 0;
   out_8559200125278044823[6] = 0;
   out_8559200125278044823[7] = 0;
   out_8559200125278044823[8] = 0;
}
void h_29(double *state, double *unused, double *out_835986829096841994) {
   out_835986829096841994[0] = state[1];
}
void H_29(double *state, double *unused, double *out_5874205469163227728) {
   out_5874205469163227728[0] = 0;
   out_5874205469163227728[1] = 1;
   out_5874205469163227728[2] = 0;
   out_5874205469163227728[3] = 0;
   out_5874205469163227728[4] = 0;
   out_5874205469163227728[5] = 0;
   out_5874205469163227728[6] = 0;
   out_5874205469163227728[7] = 0;
   out_5874205469163227728[8] = 0;
}
void h_28(double *state, double *unused, double *out_7988795674558869626) {
   out_7988795674558869626[0] = state[0];
}
void H_28(double *state, double *unused, double *out_7490139587476793314) {
   out_7490139587476793314[0] = 1;
   out_7490139587476793314[1] = 0;
   out_7490139587476793314[2] = 0;
   out_7490139587476793314[3] = 0;
   out_7490139587476793314[4] = 0;
   out_7490139587476793314[5] = 0;
   out_7490139587476793314[6] = 0;
   out_7490139587476793314[7] = 0;
   out_7490139587476793314[8] = 0;
}
void h_31(double *state, double *unused, double *out_2762335456137476430) {
   out_2762335456137476430[0] = state[8];
}
void H_31(double *state, double *unused, double *out_5176262880617275377) {
   out_5176262880617275377[0] = 0;
   out_5176262880617275377[1] = 0;
   out_5176262880617275377[2] = 0;
   out_5176262880617275377[3] = 0;
   out_5176262880617275377[4] = 0;
   out_5176262880617275377[5] = 0;
   out_5176262880617275377[6] = 0;
   out_5176262880617275377[7] = 0;
   out_5176262880617275377[8] = 1;
}
#include <eigen3/Eigen/Dense>
#include <iostream>

typedef Eigen::Matrix<double, DIM, DIM, Eigen::RowMajor> DDM;
typedef Eigen::Matrix<double, EDIM, EDIM, Eigen::RowMajor> EEM;
typedef Eigen::Matrix<double, DIM, EDIM, Eigen::RowMajor> DEM;

void predict(double *in_x, double *in_P, double *in_Q, double dt) {
  typedef Eigen::Matrix<double, MEDIM, MEDIM, Eigen::RowMajor> RRM;

  double nx[DIM] = {0};
  double in_F[EDIM*EDIM] = {0};

  // functions from sympy
  f_fun(in_x, dt, nx);
  F_fun(in_x, dt, in_F);


  EEM F(in_F);
  EEM P(in_P);
  EEM Q(in_Q);

  RRM F_main = F.topLeftCorner(MEDIM, MEDIM);
  P.topLeftCorner(MEDIM, MEDIM) = (F_main * P.topLeftCorner(MEDIM, MEDIM)) * F_main.transpose();
  P.topRightCorner(MEDIM, EDIM - MEDIM) = F_main * P.topRightCorner(MEDIM, EDIM - MEDIM);
  P.bottomLeftCorner(EDIM - MEDIM, MEDIM) = P.bottomLeftCorner(EDIM - MEDIM, MEDIM) * F_main.transpose();

  P = P + dt*Q;

  // copy out state
  memcpy(in_x, nx, DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
}

// note: extra_args dim only correct when null space projecting
// otherwise 1
template <int ZDIM, int EADIM, bool MAHA_TEST>
void update(double *in_x, double *in_P, Hfun h_fun, Hfun H_fun, Hfun Hea_fun, double *in_z, double *in_R, double *in_ea, double MAHA_THRESHOLD) {
  typedef Eigen::Matrix<double, ZDIM, ZDIM, Eigen::RowMajor> ZZM;
  typedef Eigen::Matrix<double, ZDIM, DIM, Eigen::RowMajor> ZDM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, EDIM, Eigen::RowMajor> XEM;
  //typedef Eigen::Matrix<double, EDIM, ZDIM, Eigen::RowMajor> EZM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, 1> X1M;
  typedef Eigen::Matrix<double, Eigen::Dynamic, Eigen::Dynamic, Eigen::RowMajor> XXM;

  double in_hx[ZDIM] = {0};
  double in_H[ZDIM * DIM] = {0};
  double in_H_mod[EDIM * DIM] = {0};
  double delta_x[EDIM] = {0};
  double x_new[DIM] = {0};


  // state x, P
  Eigen::Matrix<double, ZDIM, 1> z(in_z);
  EEM P(in_P);
  ZZM pre_R(in_R);

  // functions from sympy
  h_fun(in_x, in_ea, in_hx);
  H_fun(in_x, in_ea, in_H);
  ZDM pre_H(in_H);

  // get y (y = z - hx)
  Eigen::Matrix<double, ZDIM, 1> pre_y(in_hx); pre_y = z - pre_y;
  X1M y; XXM H; XXM R;
  if (Hea_fun){
    typedef Eigen::Matrix<double, ZDIM, EADIM, Eigen::RowMajor> ZAM;
    double in_Hea[ZDIM * EADIM] = {0};
    Hea_fun(in_x, in_ea, in_Hea);
    ZAM Hea(in_Hea);
    XXM A = Hea.transpose().fullPivLu().kernel();


    y = A.transpose() * pre_y;
    H = A.transpose() * pre_H;
    R = A.transpose() * pre_R * A;
  } else {
    y = pre_y;
    H = pre_H;
    R = pre_R;
  }
  // get modified H
  H_mod_fun(in_x, in_H_mod);
  DEM H_mod(in_H_mod);
  XEM H_err = H * H_mod;

  // Do mahalobis distance test
  if (MAHA_TEST){
    XXM a = (H_err * P * H_err.transpose() + R).inverse();
    double maha_dist = y.transpose() * a * y;
    if (maha_dist > MAHA_THRESHOLD){
      R = 1.0e16 * R;
    }
  }

  // Outlier resilient weighting
  double weight = 1;//(1.5)/(1 + y.squaredNorm()/R.sum());

  // kalman gains and I_KH
  XXM S = ((H_err * P) * H_err.transpose()) + R/weight;
  XEM KT = S.fullPivLu().solve(H_err * P.transpose());
  //EZM K = KT.transpose(); TODO: WHY DOES THIS NOT COMPILE?
  //EZM K = S.fullPivLu().solve(H_err * P.transpose()).transpose();
  //std::cout << "Here is the matrix rot:\n" << K << std::endl;
  EEM I_KH = Eigen::Matrix<double, EDIM, EDIM>::Identity() - (KT.transpose() * H_err);

  // update state by injecting dx
  Eigen::Matrix<double, EDIM, 1> dx(delta_x);
  dx  = (KT.transpose() * y);
  memcpy(delta_x, dx.data(), EDIM * sizeof(double));
  err_fun(in_x, delta_x, x_new);
  Eigen::Matrix<double, DIM, 1> x(x_new);

  // update cov
  P = ((I_KH * P) * I_KH.transpose()) + ((KT.transpose() * R) * KT);

  // copy out state
  memcpy(in_x, x.data(), DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
  memcpy(in_z, y.data(), y.rows() * sizeof(double));
}




}
extern "C" {

void car_update_25(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_25, H_25, NULL, in_z, in_R, in_ea, MAHA_THRESH_25);
}
void car_update_24(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<2, 3, 0>(in_x, in_P, h_24, H_24, NULL, in_z, in_R, in_ea, MAHA_THRESH_24);
}
void car_update_30(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_30, H_30, NULL, in_z, in_R, in_ea, MAHA_THRESH_30);
}
void car_update_26(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_26, H_26, NULL, in_z, in_R, in_ea, MAHA_THRESH_26);
}
void car_update_27(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_27, H_27, NULL, in_z, in_R, in_ea, MAHA_THRESH_27);
}
void car_update_29(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_29, H_29, NULL, in_z, in_R, in_ea, MAHA_THRESH_29);
}
void car_update_28(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_28, H_28, NULL, in_z, in_R, in_ea, MAHA_THRESH_28);
}
void car_update_31(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_31, H_31, NULL, in_z, in_R, in_ea, MAHA_THRESH_31);
}
void car_err_fun(double *nom_x, double *delta_x, double *out_7742373539229372238) {
  err_fun(nom_x, delta_x, out_7742373539229372238);
}
void car_inv_err_fun(double *nom_x, double *true_x, double *out_2855420627269255561) {
  inv_err_fun(nom_x, true_x, out_2855420627269255561);
}
void car_H_mod_fun(double *state, double *out_1622636268750823272) {
  H_mod_fun(state, out_1622636268750823272);
}
void car_f_fun(double *state, double dt, double *out_1938677022014171766) {
  f_fun(state,  dt, out_1938677022014171766);
}
void car_F_fun(double *state, double dt, double *out_3419676613218462446) {
  F_fun(state,  dt, out_3419676613218462446);
}
void car_h_25(double *state, double *unused, double *out_4008499770212874506) {
  h_25(state, unused, out_4008499770212874506);
}
void car_H_25(double *state, double *unused, double *out_8902769771984868539) {
  H_25(state, unused, out_8902769771984868539);
}
void car_h_24(double *state, double *unused, double *out_5646328677025742460) {
  h_24(state, unused, out_5646328677025742460);
}
void car_H_24(double *state, double *unused, double *out_8703542517542638085) {
  H_24(state, unused, out_8703542517542638085);
}
void car_h_30(double *state, double *unused, double *out_4165686438564003651) {
  h_30(state, unused, out_4165686438564003651);
}
void car_H_30(double *state, double *unused, double *out_6384436813477619912) {
  H_30(state, unused, out_6384436813477619912);
}
void car_h_26(double *state, double *unused, double *out_4769002323240481168) {
  h_26(state, unused, out_4769002323240481168);
}
void car_H_26(double *state, double *unused, double *out_5802470982850626853) {
  H_26(state, unused, out_5802470982850626853);
}
void car_h_27(double *state, double *unused, double *out_7045285821657207191) {
  h_27(state, unused, out_7045285821657207191);
}
void car_H_27(double *state, double *unused, double *out_8559200125278044823) {
  H_27(state, unused, out_8559200125278044823);
}
void car_h_29(double *state, double *unused, double *out_835986829096841994) {
  h_29(state, unused, out_835986829096841994);
}
void car_H_29(double *state, double *unused, double *out_5874205469163227728) {
  H_29(state, unused, out_5874205469163227728);
}
void car_h_28(double *state, double *unused, double *out_7988795674558869626) {
  h_28(state, unused, out_7988795674558869626);
}
void car_H_28(double *state, double *unused, double *out_7490139587476793314) {
  H_28(state, unused, out_7490139587476793314);
}
void car_h_31(double *state, double *unused, double *out_2762335456137476430) {
  h_31(state, unused, out_2762335456137476430);
}
void car_H_31(double *state, double *unused, double *out_5176262880617275377) {
  H_31(state, unused, out_5176262880617275377);
}
void car_predict(double *in_x, double *in_P, double *in_Q, double dt) {
  predict(in_x, in_P, in_Q, dt);
}
void car_set_mass(double x) {
  set_mass(x);
}
void car_set_rotational_inertia(double x) {
  set_rotational_inertia(x);
}
void car_set_center_to_front(double x) {
  set_center_to_front(x);
}
void car_set_center_to_rear(double x) {
  set_center_to_rear(x);
}
void car_set_stiffness_front(double x) {
  set_stiffness_front(x);
}
void car_set_stiffness_rear(double x) {
  set_stiffness_rear(x);
}
}

const EKF car = {
  .name = "car",
  .kinds = { 25, 24, 30, 26, 27, 29, 28, 31 },
  .feature_kinds = {  },
  .f_fun = car_f_fun,
  .F_fun = car_F_fun,
  .err_fun = car_err_fun,
  .inv_err_fun = car_inv_err_fun,
  .H_mod_fun = car_H_mod_fun,
  .predict = car_predict,
  .hs = {
    { 25, car_h_25 },
    { 24, car_h_24 },
    { 30, car_h_30 },
    { 26, car_h_26 },
    { 27, car_h_27 },
    { 29, car_h_29 },
    { 28, car_h_28 },
    { 31, car_h_31 },
  },
  .Hs = {
    { 25, car_H_25 },
    { 24, car_H_24 },
    { 30, car_H_30 },
    { 26, car_H_26 },
    { 27, car_H_27 },
    { 29, car_H_29 },
    { 28, car_H_28 },
    { 31, car_H_31 },
  },
  .updates = {
    { 25, car_update_25 },
    { 24, car_update_24 },
    { 30, car_update_30 },
    { 26, car_update_26 },
    { 27, car_update_27 },
    { 29, car_update_29 },
    { 28, car_update_28 },
    { 31, car_update_31 },
  },
  .Hes = {
  },
  .sets = {
    { "mass", car_set_mass },
    { "rotational_inertia", car_set_rotational_inertia },
    { "center_to_front", car_set_center_to_front },
    { "center_to_rear", car_set_center_to_rear },
    { "stiffness_front", car_set_stiffness_front },
    { "stiffness_rear", car_set_stiffness_rear },
  },
  .extra_routines = {
  },
};

ekf_lib_init(car)
