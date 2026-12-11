#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void car_update_25(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_24(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_30(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_26(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_27(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_29(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_28(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_31(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_err_fun(double *nom_x, double *delta_x, double *out_7742373539229372238);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_2855420627269255561);
void car_H_mod_fun(double *state, double *out_1622636268750823272);
void car_f_fun(double *state, double dt, double *out_1938677022014171766);
void car_F_fun(double *state, double dt, double *out_3419676613218462446);
void car_h_25(double *state, double *unused, double *out_4008499770212874506);
void car_H_25(double *state, double *unused, double *out_8902769771984868539);
void car_h_24(double *state, double *unused, double *out_5646328677025742460);
void car_H_24(double *state, double *unused, double *out_8703542517542638085);
void car_h_30(double *state, double *unused, double *out_4165686438564003651);
void car_H_30(double *state, double *unused, double *out_6384436813477619912);
void car_h_26(double *state, double *unused, double *out_4769002323240481168);
void car_H_26(double *state, double *unused, double *out_5802470982850626853);
void car_h_27(double *state, double *unused, double *out_7045285821657207191);
void car_H_27(double *state, double *unused, double *out_8559200125278044823);
void car_h_29(double *state, double *unused, double *out_835986829096841994);
void car_H_29(double *state, double *unused, double *out_5874205469163227728);
void car_h_28(double *state, double *unused, double *out_7988795674558869626);
void car_H_28(double *state, double *unused, double *out_7490139587476793314);
void car_h_31(double *state, double *unused, double *out_2762335456137476430);
void car_H_31(double *state, double *unused, double *out_5176262880617275377);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_mass(double x);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}