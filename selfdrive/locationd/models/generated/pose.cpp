#include "pose.h"

namespace {
#define DIM 18
#define EDIM 18
#define MEDIM 18
typedef void (*Hfun)(double *, double *, double *);
const static double MAHA_THRESH_4 = 7.814727903251177;
const static double MAHA_THRESH_10 = 7.814727903251177;
const static double MAHA_THRESH_13 = 7.814727903251177;
const static double MAHA_THRESH_14 = 7.814727903251177;

/******************************************************************************
 *                      Code generated with SymPy 1.13.3                      *
 *                                                                            *
 *              See http://www.sympy.org/ for more information.               *
 *                                                                            *
 *                         This file is part of 'ekf'                         *
 ******************************************************************************/
void err_fun(double *nom_x, double *delta_x, double *out_523538869113453706) {
   out_523538869113453706[0] = delta_x[0] + nom_x[0];
   out_523538869113453706[1] = delta_x[1] + nom_x[1];
   out_523538869113453706[2] = delta_x[2] + nom_x[2];
   out_523538869113453706[3] = delta_x[3] + nom_x[3];
   out_523538869113453706[4] = delta_x[4] + nom_x[4];
   out_523538869113453706[5] = delta_x[5] + nom_x[5];
   out_523538869113453706[6] = delta_x[6] + nom_x[6];
   out_523538869113453706[7] = delta_x[7] + nom_x[7];
   out_523538869113453706[8] = delta_x[8] + nom_x[8];
   out_523538869113453706[9] = delta_x[9] + nom_x[9];
   out_523538869113453706[10] = delta_x[10] + nom_x[10];
   out_523538869113453706[11] = delta_x[11] + nom_x[11];
   out_523538869113453706[12] = delta_x[12] + nom_x[12];
   out_523538869113453706[13] = delta_x[13] + nom_x[13];
   out_523538869113453706[14] = delta_x[14] + nom_x[14];
   out_523538869113453706[15] = delta_x[15] + nom_x[15];
   out_523538869113453706[16] = delta_x[16] + nom_x[16];
   out_523538869113453706[17] = delta_x[17] + nom_x[17];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_5747904309587164908) {
   out_5747904309587164908[0] = -nom_x[0] + true_x[0];
   out_5747904309587164908[1] = -nom_x[1] + true_x[1];
   out_5747904309587164908[2] = -nom_x[2] + true_x[2];
   out_5747904309587164908[3] = -nom_x[3] + true_x[3];
   out_5747904309587164908[4] = -nom_x[4] + true_x[4];
   out_5747904309587164908[5] = -nom_x[5] + true_x[5];
   out_5747904309587164908[6] = -nom_x[6] + true_x[6];
   out_5747904309587164908[7] = -nom_x[7] + true_x[7];
   out_5747904309587164908[8] = -nom_x[8] + true_x[8];
   out_5747904309587164908[9] = -nom_x[9] + true_x[9];
   out_5747904309587164908[10] = -nom_x[10] + true_x[10];
   out_5747904309587164908[11] = -nom_x[11] + true_x[11];
   out_5747904309587164908[12] = -nom_x[12] + true_x[12];
   out_5747904309587164908[13] = -nom_x[13] + true_x[13];
   out_5747904309587164908[14] = -nom_x[14] + true_x[14];
   out_5747904309587164908[15] = -nom_x[15] + true_x[15];
   out_5747904309587164908[16] = -nom_x[16] + true_x[16];
   out_5747904309587164908[17] = -nom_x[17] + true_x[17];
}
void H_mod_fun(double *state, double *out_3742100322130266353) {
   out_3742100322130266353[0] = 1.0;
   out_3742100322130266353[1] = 0.0;
   out_3742100322130266353[2] = 0.0;
   out_3742100322130266353[3] = 0.0;
   out_3742100322130266353[4] = 0.0;
   out_3742100322130266353[5] = 0.0;
   out_3742100322130266353[6] = 0.0;
   out_3742100322130266353[7] = 0.0;
   out_3742100322130266353[8] = 0.0;
   out_3742100322130266353[9] = 0.0;
   out_3742100322130266353[10] = 0.0;
   out_3742100322130266353[11] = 0.0;
   out_3742100322130266353[12] = 0.0;
   out_3742100322130266353[13] = 0.0;
   out_3742100322130266353[14] = 0.0;
   out_3742100322130266353[15] = 0.0;
   out_3742100322130266353[16] = 0.0;
   out_3742100322130266353[17] = 0.0;
   out_3742100322130266353[18] = 0.0;
   out_3742100322130266353[19] = 1.0;
   out_3742100322130266353[20] = 0.0;
   out_3742100322130266353[21] = 0.0;
   out_3742100322130266353[22] = 0.0;
   out_3742100322130266353[23] = 0.0;
   out_3742100322130266353[24] = 0.0;
   out_3742100322130266353[25] = 0.0;
   out_3742100322130266353[26] = 0.0;
   out_3742100322130266353[27] = 0.0;
   out_3742100322130266353[28] = 0.0;
   out_3742100322130266353[29] = 0.0;
   out_3742100322130266353[30] = 0.0;
   out_3742100322130266353[31] = 0.0;
   out_3742100322130266353[32] = 0.0;
   out_3742100322130266353[33] = 0.0;
   out_3742100322130266353[34] = 0.0;
   out_3742100322130266353[35] = 0.0;
   out_3742100322130266353[36] = 0.0;
   out_3742100322130266353[37] = 0.0;
   out_3742100322130266353[38] = 1.0;
   out_3742100322130266353[39] = 0.0;
   out_3742100322130266353[40] = 0.0;
   out_3742100322130266353[41] = 0.0;
   out_3742100322130266353[42] = 0.0;
   out_3742100322130266353[43] = 0.0;
   out_3742100322130266353[44] = 0.0;
   out_3742100322130266353[45] = 0.0;
   out_3742100322130266353[46] = 0.0;
   out_3742100322130266353[47] = 0.0;
   out_3742100322130266353[48] = 0.0;
   out_3742100322130266353[49] = 0.0;
   out_3742100322130266353[50] = 0.0;
   out_3742100322130266353[51] = 0.0;
   out_3742100322130266353[52] = 0.0;
   out_3742100322130266353[53] = 0.0;
   out_3742100322130266353[54] = 0.0;
   out_3742100322130266353[55] = 0.0;
   out_3742100322130266353[56] = 0.0;
   out_3742100322130266353[57] = 1.0;
   out_3742100322130266353[58] = 0.0;
   out_3742100322130266353[59] = 0.0;
   out_3742100322130266353[60] = 0.0;
   out_3742100322130266353[61] = 0.0;
   out_3742100322130266353[62] = 0.0;
   out_3742100322130266353[63] = 0.0;
   out_3742100322130266353[64] = 0.0;
   out_3742100322130266353[65] = 0.0;
   out_3742100322130266353[66] = 0.0;
   out_3742100322130266353[67] = 0.0;
   out_3742100322130266353[68] = 0.0;
   out_3742100322130266353[69] = 0.0;
   out_3742100322130266353[70] = 0.0;
   out_3742100322130266353[71] = 0.0;
   out_3742100322130266353[72] = 0.0;
   out_3742100322130266353[73] = 0.0;
   out_3742100322130266353[74] = 0.0;
   out_3742100322130266353[75] = 0.0;
   out_3742100322130266353[76] = 1.0;
   out_3742100322130266353[77] = 0.0;
   out_3742100322130266353[78] = 0.0;
   out_3742100322130266353[79] = 0.0;
   out_3742100322130266353[80] = 0.0;
   out_3742100322130266353[81] = 0.0;
   out_3742100322130266353[82] = 0.0;
   out_3742100322130266353[83] = 0.0;
   out_3742100322130266353[84] = 0.0;
   out_3742100322130266353[85] = 0.0;
   out_3742100322130266353[86] = 0.0;
   out_3742100322130266353[87] = 0.0;
   out_3742100322130266353[88] = 0.0;
   out_3742100322130266353[89] = 0.0;
   out_3742100322130266353[90] = 0.0;
   out_3742100322130266353[91] = 0.0;
   out_3742100322130266353[92] = 0.0;
   out_3742100322130266353[93] = 0.0;
   out_3742100322130266353[94] = 0.0;
   out_3742100322130266353[95] = 1.0;
   out_3742100322130266353[96] = 0.0;
   out_3742100322130266353[97] = 0.0;
   out_3742100322130266353[98] = 0.0;
   out_3742100322130266353[99] = 0.0;
   out_3742100322130266353[100] = 0.0;
   out_3742100322130266353[101] = 0.0;
   out_3742100322130266353[102] = 0.0;
   out_3742100322130266353[103] = 0.0;
   out_3742100322130266353[104] = 0.0;
   out_3742100322130266353[105] = 0.0;
   out_3742100322130266353[106] = 0.0;
   out_3742100322130266353[107] = 0.0;
   out_3742100322130266353[108] = 0.0;
   out_3742100322130266353[109] = 0.0;
   out_3742100322130266353[110] = 0.0;
   out_3742100322130266353[111] = 0.0;
   out_3742100322130266353[112] = 0.0;
   out_3742100322130266353[113] = 0.0;
   out_3742100322130266353[114] = 1.0;
   out_3742100322130266353[115] = 0.0;
   out_3742100322130266353[116] = 0.0;
   out_3742100322130266353[117] = 0.0;
   out_3742100322130266353[118] = 0.0;
   out_3742100322130266353[119] = 0.0;
   out_3742100322130266353[120] = 0.0;
   out_3742100322130266353[121] = 0.0;
   out_3742100322130266353[122] = 0.0;
   out_3742100322130266353[123] = 0.0;
   out_3742100322130266353[124] = 0.0;
   out_3742100322130266353[125] = 0.0;
   out_3742100322130266353[126] = 0.0;
   out_3742100322130266353[127] = 0.0;
   out_3742100322130266353[128] = 0.0;
   out_3742100322130266353[129] = 0.0;
   out_3742100322130266353[130] = 0.0;
   out_3742100322130266353[131] = 0.0;
   out_3742100322130266353[132] = 0.0;
   out_3742100322130266353[133] = 1.0;
   out_3742100322130266353[134] = 0.0;
   out_3742100322130266353[135] = 0.0;
   out_3742100322130266353[136] = 0.0;
   out_3742100322130266353[137] = 0.0;
   out_3742100322130266353[138] = 0.0;
   out_3742100322130266353[139] = 0.0;
   out_3742100322130266353[140] = 0.0;
   out_3742100322130266353[141] = 0.0;
   out_3742100322130266353[142] = 0.0;
   out_3742100322130266353[143] = 0.0;
   out_3742100322130266353[144] = 0.0;
   out_3742100322130266353[145] = 0.0;
   out_3742100322130266353[146] = 0.0;
   out_3742100322130266353[147] = 0.0;
   out_3742100322130266353[148] = 0.0;
   out_3742100322130266353[149] = 0.0;
   out_3742100322130266353[150] = 0.0;
   out_3742100322130266353[151] = 0.0;
   out_3742100322130266353[152] = 1.0;
   out_3742100322130266353[153] = 0.0;
   out_3742100322130266353[154] = 0.0;
   out_3742100322130266353[155] = 0.0;
   out_3742100322130266353[156] = 0.0;
   out_3742100322130266353[157] = 0.0;
   out_3742100322130266353[158] = 0.0;
   out_3742100322130266353[159] = 0.0;
   out_3742100322130266353[160] = 0.0;
   out_3742100322130266353[161] = 0.0;
   out_3742100322130266353[162] = 0.0;
   out_3742100322130266353[163] = 0.0;
   out_3742100322130266353[164] = 0.0;
   out_3742100322130266353[165] = 0.0;
   out_3742100322130266353[166] = 0.0;
   out_3742100322130266353[167] = 0.0;
   out_3742100322130266353[168] = 0.0;
   out_3742100322130266353[169] = 0.0;
   out_3742100322130266353[170] = 0.0;
   out_3742100322130266353[171] = 1.0;
   out_3742100322130266353[172] = 0.0;
   out_3742100322130266353[173] = 0.0;
   out_3742100322130266353[174] = 0.0;
   out_3742100322130266353[175] = 0.0;
   out_3742100322130266353[176] = 0.0;
   out_3742100322130266353[177] = 0.0;
   out_3742100322130266353[178] = 0.0;
   out_3742100322130266353[179] = 0.0;
   out_3742100322130266353[180] = 0.0;
   out_3742100322130266353[181] = 0.0;
   out_3742100322130266353[182] = 0.0;
   out_3742100322130266353[183] = 0.0;
   out_3742100322130266353[184] = 0.0;
   out_3742100322130266353[185] = 0.0;
   out_3742100322130266353[186] = 0.0;
   out_3742100322130266353[187] = 0.0;
   out_3742100322130266353[188] = 0.0;
   out_3742100322130266353[189] = 0.0;
   out_3742100322130266353[190] = 1.0;
   out_3742100322130266353[191] = 0.0;
   out_3742100322130266353[192] = 0.0;
   out_3742100322130266353[193] = 0.0;
   out_3742100322130266353[194] = 0.0;
   out_3742100322130266353[195] = 0.0;
   out_3742100322130266353[196] = 0.0;
   out_3742100322130266353[197] = 0.0;
   out_3742100322130266353[198] = 0.0;
   out_3742100322130266353[199] = 0.0;
   out_3742100322130266353[200] = 0.0;
   out_3742100322130266353[201] = 0.0;
   out_3742100322130266353[202] = 0.0;
   out_3742100322130266353[203] = 0.0;
   out_3742100322130266353[204] = 0.0;
   out_3742100322130266353[205] = 0.0;
   out_3742100322130266353[206] = 0.0;
   out_3742100322130266353[207] = 0.0;
   out_3742100322130266353[208] = 0.0;
   out_3742100322130266353[209] = 1.0;
   out_3742100322130266353[210] = 0.0;
   out_3742100322130266353[211] = 0.0;
   out_3742100322130266353[212] = 0.0;
   out_3742100322130266353[213] = 0.0;
   out_3742100322130266353[214] = 0.0;
   out_3742100322130266353[215] = 0.0;
   out_3742100322130266353[216] = 0.0;
   out_3742100322130266353[217] = 0.0;
   out_3742100322130266353[218] = 0.0;
   out_3742100322130266353[219] = 0.0;
   out_3742100322130266353[220] = 0.0;
   out_3742100322130266353[221] = 0.0;
   out_3742100322130266353[222] = 0.0;
   out_3742100322130266353[223] = 0.0;
   out_3742100322130266353[224] = 0.0;
   out_3742100322130266353[225] = 0.0;
   out_3742100322130266353[226] = 0.0;
   out_3742100322130266353[227] = 0.0;
   out_3742100322130266353[228] = 1.0;
   out_3742100322130266353[229] = 0.0;
   out_3742100322130266353[230] = 0.0;
   out_3742100322130266353[231] = 0.0;
   out_3742100322130266353[232] = 0.0;
   out_3742100322130266353[233] = 0.0;
   out_3742100322130266353[234] = 0.0;
   out_3742100322130266353[235] = 0.0;
   out_3742100322130266353[236] = 0.0;
   out_3742100322130266353[237] = 0.0;
   out_3742100322130266353[238] = 0.0;
   out_3742100322130266353[239] = 0.0;
   out_3742100322130266353[240] = 0.0;
   out_3742100322130266353[241] = 0.0;
   out_3742100322130266353[242] = 0.0;
   out_3742100322130266353[243] = 0.0;
   out_3742100322130266353[244] = 0.0;
   out_3742100322130266353[245] = 0.0;
   out_3742100322130266353[246] = 0.0;
   out_3742100322130266353[247] = 1.0;
   out_3742100322130266353[248] = 0.0;
   out_3742100322130266353[249] = 0.0;
   out_3742100322130266353[250] = 0.0;
   out_3742100322130266353[251] = 0.0;
   out_3742100322130266353[252] = 0.0;
   out_3742100322130266353[253] = 0.0;
   out_3742100322130266353[254] = 0.0;
   out_3742100322130266353[255] = 0.0;
   out_3742100322130266353[256] = 0.0;
   out_3742100322130266353[257] = 0.0;
   out_3742100322130266353[258] = 0.0;
   out_3742100322130266353[259] = 0.0;
   out_3742100322130266353[260] = 0.0;
   out_3742100322130266353[261] = 0.0;
   out_3742100322130266353[262] = 0.0;
   out_3742100322130266353[263] = 0.0;
   out_3742100322130266353[264] = 0.0;
   out_3742100322130266353[265] = 0.0;
   out_3742100322130266353[266] = 1.0;
   out_3742100322130266353[267] = 0.0;
   out_3742100322130266353[268] = 0.0;
   out_3742100322130266353[269] = 0.0;
   out_3742100322130266353[270] = 0.0;
   out_3742100322130266353[271] = 0.0;
   out_3742100322130266353[272] = 0.0;
   out_3742100322130266353[273] = 0.0;
   out_3742100322130266353[274] = 0.0;
   out_3742100322130266353[275] = 0.0;
   out_3742100322130266353[276] = 0.0;
   out_3742100322130266353[277] = 0.0;
   out_3742100322130266353[278] = 0.0;
   out_3742100322130266353[279] = 0.0;
   out_3742100322130266353[280] = 0.0;
   out_3742100322130266353[281] = 0.0;
   out_3742100322130266353[282] = 0.0;
   out_3742100322130266353[283] = 0.0;
   out_3742100322130266353[284] = 0.0;
   out_3742100322130266353[285] = 1.0;
   out_3742100322130266353[286] = 0.0;
   out_3742100322130266353[287] = 0.0;
   out_3742100322130266353[288] = 0.0;
   out_3742100322130266353[289] = 0.0;
   out_3742100322130266353[290] = 0.0;
   out_3742100322130266353[291] = 0.0;
   out_3742100322130266353[292] = 0.0;
   out_3742100322130266353[293] = 0.0;
   out_3742100322130266353[294] = 0.0;
   out_3742100322130266353[295] = 0.0;
   out_3742100322130266353[296] = 0.0;
   out_3742100322130266353[297] = 0.0;
   out_3742100322130266353[298] = 0.0;
   out_3742100322130266353[299] = 0.0;
   out_3742100322130266353[300] = 0.0;
   out_3742100322130266353[301] = 0.0;
   out_3742100322130266353[302] = 0.0;
   out_3742100322130266353[303] = 0.0;
   out_3742100322130266353[304] = 1.0;
   out_3742100322130266353[305] = 0.0;
   out_3742100322130266353[306] = 0.0;
   out_3742100322130266353[307] = 0.0;
   out_3742100322130266353[308] = 0.0;
   out_3742100322130266353[309] = 0.0;
   out_3742100322130266353[310] = 0.0;
   out_3742100322130266353[311] = 0.0;
   out_3742100322130266353[312] = 0.0;
   out_3742100322130266353[313] = 0.0;
   out_3742100322130266353[314] = 0.0;
   out_3742100322130266353[315] = 0.0;
   out_3742100322130266353[316] = 0.0;
   out_3742100322130266353[317] = 0.0;
   out_3742100322130266353[318] = 0.0;
   out_3742100322130266353[319] = 0.0;
   out_3742100322130266353[320] = 0.0;
   out_3742100322130266353[321] = 0.0;
   out_3742100322130266353[322] = 0.0;
   out_3742100322130266353[323] = 1.0;
}
void f_fun(double *state, double dt, double *out_2553755275595908816) {
   out_2553755275595908816[0] = atan2((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), -(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]));
   out_2553755275595908816[1] = asin(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]));
   out_2553755275595908816[2] = atan2(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), -(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]));
   out_2553755275595908816[3] = dt*state[12] + state[3];
   out_2553755275595908816[4] = dt*state[13] + state[4];
   out_2553755275595908816[5] = dt*state[14] + state[5];
   out_2553755275595908816[6] = state[6];
   out_2553755275595908816[7] = state[7];
   out_2553755275595908816[8] = state[8];
   out_2553755275595908816[9] = state[9];
   out_2553755275595908816[10] = state[10];
   out_2553755275595908816[11] = state[11];
   out_2553755275595908816[12] = state[12];
   out_2553755275595908816[13] = state[13];
   out_2553755275595908816[14] = state[14];
   out_2553755275595908816[15] = state[15];
   out_2553755275595908816[16] = state[16];
   out_2553755275595908816[17] = state[17];
}
void F_fun(double *state, double dt, double *out_9024859541221967422) {
   out_9024859541221967422[0] = ((-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*cos(state[0])*cos(state[1]) - sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*cos(state[0])*cos(state[1]) - sin(dt*state[6])*sin(state[0])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_9024859541221967422[1] = ((-sin(dt*state[6])*sin(dt*state[8]) - sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*cos(state[1]) - (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*sin(state[1]) - sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(state[0]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*sin(state[1]) + (-sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) + sin(dt*state[8])*cos(dt*state[6]))*cos(state[1]) - sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(state[0]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_9024859541221967422[2] = 0;
   out_9024859541221967422[3] = 0;
   out_9024859541221967422[4] = 0;
   out_9024859541221967422[5] = 0;
   out_9024859541221967422[6] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(dt*cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) - dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_9024859541221967422[7] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*sin(dt*state[7])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[6])*sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) - dt*sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[7])*cos(dt*state[6])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[8])*sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]) - dt*sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_9024859541221967422[8] = ((dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((dt*sin(dt*state[6])*sin(dt*state[8]) + dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_9024859541221967422[9] = 0;
   out_9024859541221967422[10] = 0;
   out_9024859541221967422[11] = 0;
   out_9024859541221967422[12] = 0;
   out_9024859541221967422[13] = 0;
   out_9024859541221967422[14] = 0;
   out_9024859541221967422[15] = 0;
   out_9024859541221967422[16] = 0;
   out_9024859541221967422[17] = 0;
   out_9024859541221967422[18] = (-sin(dt*state[7])*sin(state[0])*cos(state[1]) - sin(dt*state[8])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_9024859541221967422[19] = (-sin(dt*state[7])*sin(state[1])*cos(state[0]) + sin(dt*state[8])*sin(state[0])*sin(state[1])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_9024859541221967422[20] = 0;
   out_9024859541221967422[21] = 0;
   out_9024859541221967422[22] = 0;
   out_9024859541221967422[23] = 0;
   out_9024859541221967422[24] = 0;
   out_9024859541221967422[25] = (dt*sin(dt*state[7])*sin(dt*state[8])*sin(state[0])*cos(state[1]) - dt*sin(dt*state[7])*sin(state[1])*cos(dt*state[8]) + dt*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_9024859541221967422[26] = (-dt*sin(dt*state[8])*sin(state[1])*cos(dt*state[7]) - dt*sin(state[0])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_9024859541221967422[27] = 0;
   out_9024859541221967422[28] = 0;
   out_9024859541221967422[29] = 0;
   out_9024859541221967422[30] = 0;
   out_9024859541221967422[31] = 0;
   out_9024859541221967422[32] = 0;
   out_9024859541221967422[33] = 0;
   out_9024859541221967422[34] = 0;
   out_9024859541221967422[35] = 0;
   out_9024859541221967422[36] = ((sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_9024859541221967422[37] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-sin(dt*state[7])*sin(state[2])*cos(state[0])*cos(state[1]) + sin(dt*state[8])*sin(state[0])*sin(state[2])*cos(dt*state[7])*cos(state[1]) - sin(state[1])*sin(state[2])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(-sin(dt*state[7])*cos(state[0])*cos(state[1])*cos(state[2]) + sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1])*cos(state[2]) - sin(state[1])*cos(dt*state[7])*cos(dt*state[8])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_9024859541221967422[38] = ((-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (-sin(state[0])*sin(state[1])*sin(state[2]) - cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_9024859541221967422[39] = 0;
   out_9024859541221967422[40] = 0;
   out_9024859541221967422[41] = 0;
   out_9024859541221967422[42] = 0;
   out_9024859541221967422[43] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(dt*(sin(state[0])*cos(state[2]) - sin(state[1])*sin(state[2])*cos(state[0]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*sin(state[2])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(dt*(-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_9024859541221967422[44] = (dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*sin(state[2])*cos(dt*state[7])*cos(state[1]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + (dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[7])*cos(state[1])*cos(state[2]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_9024859541221967422[45] = 0;
   out_9024859541221967422[46] = 0;
   out_9024859541221967422[47] = 0;
   out_9024859541221967422[48] = 0;
   out_9024859541221967422[49] = 0;
   out_9024859541221967422[50] = 0;
   out_9024859541221967422[51] = 0;
   out_9024859541221967422[52] = 0;
   out_9024859541221967422[53] = 0;
   out_9024859541221967422[54] = 0;
   out_9024859541221967422[55] = 0;
   out_9024859541221967422[56] = 0;
   out_9024859541221967422[57] = 1;
   out_9024859541221967422[58] = 0;
   out_9024859541221967422[59] = 0;
   out_9024859541221967422[60] = 0;
   out_9024859541221967422[61] = 0;
   out_9024859541221967422[62] = 0;
   out_9024859541221967422[63] = 0;
   out_9024859541221967422[64] = 0;
   out_9024859541221967422[65] = 0;
   out_9024859541221967422[66] = dt;
   out_9024859541221967422[67] = 0;
   out_9024859541221967422[68] = 0;
   out_9024859541221967422[69] = 0;
   out_9024859541221967422[70] = 0;
   out_9024859541221967422[71] = 0;
   out_9024859541221967422[72] = 0;
   out_9024859541221967422[73] = 0;
   out_9024859541221967422[74] = 0;
   out_9024859541221967422[75] = 0;
   out_9024859541221967422[76] = 1;
   out_9024859541221967422[77] = 0;
   out_9024859541221967422[78] = 0;
   out_9024859541221967422[79] = 0;
   out_9024859541221967422[80] = 0;
   out_9024859541221967422[81] = 0;
   out_9024859541221967422[82] = 0;
   out_9024859541221967422[83] = 0;
   out_9024859541221967422[84] = 0;
   out_9024859541221967422[85] = dt;
   out_9024859541221967422[86] = 0;
   out_9024859541221967422[87] = 0;
   out_9024859541221967422[88] = 0;
   out_9024859541221967422[89] = 0;
   out_9024859541221967422[90] = 0;
   out_9024859541221967422[91] = 0;
   out_9024859541221967422[92] = 0;
   out_9024859541221967422[93] = 0;
   out_9024859541221967422[94] = 0;
   out_9024859541221967422[95] = 1;
   out_9024859541221967422[96] = 0;
   out_9024859541221967422[97] = 0;
   out_9024859541221967422[98] = 0;
   out_9024859541221967422[99] = 0;
   out_9024859541221967422[100] = 0;
   out_9024859541221967422[101] = 0;
   out_9024859541221967422[102] = 0;
   out_9024859541221967422[103] = 0;
   out_9024859541221967422[104] = dt;
   out_9024859541221967422[105] = 0;
   out_9024859541221967422[106] = 0;
   out_9024859541221967422[107] = 0;
   out_9024859541221967422[108] = 0;
   out_9024859541221967422[109] = 0;
   out_9024859541221967422[110] = 0;
   out_9024859541221967422[111] = 0;
   out_9024859541221967422[112] = 0;
   out_9024859541221967422[113] = 0;
   out_9024859541221967422[114] = 1;
   out_9024859541221967422[115] = 0;
   out_9024859541221967422[116] = 0;
   out_9024859541221967422[117] = 0;
   out_9024859541221967422[118] = 0;
   out_9024859541221967422[119] = 0;
   out_9024859541221967422[120] = 0;
   out_9024859541221967422[121] = 0;
   out_9024859541221967422[122] = 0;
   out_9024859541221967422[123] = 0;
   out_9024859541221967422[124] = 0;
   out_9024859541221967422[125] = 0;
   out_9024859541221967422[126] = 0;
   out_9024859541221967422[127] = 0;
   out_9024859541221967422[128] = 0;
   out_9024859541221967422[129] = 0;
   out_9024859541221967422[130] = 0;
   out_9024859541221967422[131] = 0;
   out_9024859541221967422[132] = 0;
   out_9024859541221967422[133] = 1;
   out_9024859541221967422[134] = 0;
   out_9024859541221967422[135] = 0;
   out_9024859541221967422[136] = 0;
   out_9024859541221967422[137] = 0;
   out_9024859541221967422[138] = 0;
   out_9024859541221967422[139] = 0;
   out_9024859541221967422[140] = 0;
   out_9024859541221967422[141] = 0;
   out_9024859541221967422[142] = 0;
   out_9024859541221967422[143] = 0;
   out_9024859541221967422[144] = 0;
   out_9024859541221967422[145] = 0;
   out_9024859541221967422[146] = 0;
   out_9024859541221967422[147] = 0;
   out_9024859541221967422[148] = 0;
   out_9024859541221967422[149] = 0;
   out_9024859541221967422[150] = 0;
   out_9024859541221967422[151] = 0;
   out_9024859541221967422[152] = 1;
   out_9024859541221967422[153] = 0;
   out_9024859541221967422[154] = 0;
   out_9024859541221967422[155] = 0;
   out_9024859541221967422[156] = 0;
   out_9024859541221967422[157] = 0;
   out_9024859541221967422[158] = 0;
   out_9024859541221967422[159] = 0;
   out_9024859541221967422[160] = 0;
   out_9024859541221967422[161] = 0;
   out_9024859541221967422[162] = 0;
   out_9024859541221967422[163] = 0;
   out_9024859541221967422[164] = 0;
   out_9024859541221967422[165] = 0;
   out_9024859541221967422[166] = 0;
   out_9024859541221967422[167] = 0;
   out_9024859541221967422[168] = 0;
   out_9024859541221967422[169] = 0;
   out_9024859541221967422[170] = 0;
   out_9024859541221967422[171] = 1;
   out_9024859541221967422[172] = 0;
   out_9024859541221967422[173] = 0;
   out_9024859541221967422[174] = 0;
   out_9024859541221967422[175] = 0;
   out_9024859541221967422[176] = 0;
   out_9024859541221967422[177] = 0;
   out_9024859541221967422[178] = 0;
   out_9024859541221967422[179] = 0;
   out_9024859541221967422[180] = 0;
   out_9024859541221967422[181] = 0;
   out_9024859541221967422[182] = 0;
   out_9024859541221967422[183] = 0;
   out_9024859541221967422[184] = 0;
   out_9024859541221967422[185] = 0;
   out_9024859541221967422[186] = 0;
   out_9024859541221967422[187] = 0;
   out_9024859541221967422[188] = 0;
   out_9024859541221967422[189] = 0;
   out_9024859541221967422[190] = 1;
   out_9024859541221967422[191] = 0;
   out_9024859541221967422[192] = 0;
   out_9024859541221967422[193] = 0;
   out_9024859541221967422[194] = 0;
   out_9024859541221967422[195] = 0;
   out_9024859541221967422[196] = 0;
   out_9024859541221967422[197] = 0;
   out_9024859541221967422[198] = 0;
   out_9024859541221967422[199] = 0;
   out_9024859541221967422[200] = 0;
   out_9024859541221967422[201] = 0;
   out_9024859541221967422[202] = 0;
   out_9024859541221967422[203] = 0;
   out_9024859541221967422[204] = 0;
   out_9024859541221967422[205] = 0;
   out_9024859541221967422[206] = 0;
   out_9024859541221967422[207] = 0;
   out_9024859541221967422[208] = 0;
   out_9024859541221967422[209] = 1;
   out_9024859541221967422[210] = 0;
   out_9024859541221967422[211] = 0;
   out_9024859541221967422[212] = 0;
   out_9024859541221967422[213] = 0;
   out_9024859541221967422[214] = 0;
   out_9024859541221967422[215] = 0;
   out_9024859541221967422[216] = 0;
   out_9024859541221967422[217] = 0;
   out_9024859541221967422[218] = 0;
   out_9024859541221967422[219] = 0;
   out_9024859541221967422[220] = 0;
   out_9024859541221967422[221] = 0;
   out_9024859541221967422[222] = 0;
   out_9024859541221967422[223] = 0;
   out_9024859541221967422[224] = 0;
   out_9024859541221967422[225] = 0;
   out_9024859541221967422[226] = 0;
   out_9024859541221967422[227] = 0;
   out_9024859541221967422[228] = 1;
   out_9024859541221967422[229] = 0;
   out_9024859541221967422[230] = 0;
   out_9024859541221967422[231] = 0;
   out_9024859541221967422[232] = 0;
   out_9024859541221967422[233] = 0;
   out_9024859541221967422[234] = 0;
   out_9024859541221967422[235] = 0;
   out_9024859541221967422[236] = 0;
   out_9024859541221967422[237] = 0;
   out_9024859541221967422[238] = 0;
   out_9024859541221967422[239] = 0;
   out_9024859541221967422[240] = 0;
   out_9024859541221967422[241] = 0;
   out_9024859541221967422[242] = 0;
   out_9024859541221967422[243] = 0;
   out_9024859541221967422[244] = 0;
   out_9024859541221967422[245] = 0;
   out_9024859541221967422[246] = 0;
   out_9024859541221967422[247] = 1;
   out_9024859541221967422[248] = 0;
   out_9024859541221967422[249] = 0;
   out_9024859541221967422[250] = 0;
   out_9024859541221967422[251] = 0;
   out_9024859541221967422[252] = 0;
   out_9024859541221967422[253] = 0;
   out_9024859541221967422[254] = 0;
   out_9024859541221967422[255] = 0;
   out_9024859541221967422[256] = 0;
   out_9024859541221967422[257] = 0;
   out_9024859541221967422[258] = 0;
   out_9024859541221967422[259] = 0;
   out_9024859541221967422[260] = 0;
   out_9024859541221967422[261] = 0;
   out_9024859541221967422[262] = 0;
   out_9024859541221967422[263] = 0;
   out_9024859541221967422[264] = 0;
   out_9024859541221967422[265] = 0;
   out_9024859541221967422[266] = 1;
   out_9024859541221967422[267] = 0;
   out_9024859541221967422[268] = 0;
   out_9024859541221967422[269] = 0;
   out_9024859541221967422[270] = 0;
   out_9024859541221967422[271] = 0;
   out_9024859541221967422[272] = 0;
   out_9024859541221967422[273] = 0;
   out_9024859541221967422[274] = 0;
   out_9024859541221967422[275] = 0;
   out_9024859541221967422[276] = 0;
   out_9024859541221967422[277] = 0;
   out_9024859541221967422[278] = 0;
   out_9024859541221967422[279] = 0;
   out_9024859541221967422[280] = 0;
   out_9024859541221967422[281] = 0;
   out_9024859541221967422[282] = 0;
   out_9024859541221967422[283] = 0;
   out_9024859541221967422[284] = 0;
   out_9024859541221967422[285] = 1;
   out_9024859541221967422[286] = 0;
   out_9024859541221967422[287] = 0;
   out_9024859541221967422[288] = 0;
   out_9024859541221967422[289] = 0;
   out_9024859541221967422[290] = 0;
   out_9024859541221967422[291] = 0;
   out_9024859541221967422[292] = 0;
   out_9024859541221967422[293] = 0;
   out_9024859541221967422[294] = 0;
   out_9024859541221967422[295] = 0;
   out_9024859541221967422[296] = 0;
   out_9024859541221967422[297] = 0;
   out_9024859541221967422[298] = 0;
   out_9024859541221967422[299] = 0;
   out_9024859541221967422[300] = 0;
   out_9024859541221967422[301] = 0;
   out_9024859541221967422[302] = 0;
   out_9024859541221967422[303] = 0;
   out_9024859541221967422[304] = 1;
   out_9024859541221967422[305] = 0;
   out_9024859541221967422[306] = 0;
   out_9024859541221967422[307] = 0;
   out_9024859541221967422[308] = 0;
   out_9024859541221967422[309] = 0;
   out_9024859541221967422[310] = 0;
   out_9024859541221967422[311] = 0;
   out_9024859541221967422[312] = 0;
   out_9024859541221967422[313] = 0;
   out_9024859541221967422[314] = 0;
   out_9024859541221967422[315] = 0;
   out_9024859541221967422[316] = 0;
   out_9024859541221967422[317] = 0;
   out_9024859541221967422[318] = 0;
   out_9024859541221967422[319] = 0;
   out_9024859541221967422[320] = 0;
   out_9024859541221967422[321] = 0;
   out_9024859541221967422[322] = 0;
   out_9024859541221967422[323] = 1;
}
void h_4(double *state, double *unused, double *out_967962618977673826) {
   out_967962618977673826[0] = state[6] + state[9];
   out_967962618977673826[1] = state[7] + state[10];
   out_967962618977673826[2] = state[8] + state[11];
}
void H_4(double *state, double *unused, double *out_8356727359059582717) {
   out_8356727359059582717[0] = 0;
   out_8356727359059582717[1] = 0;
   out_8356727359059582717[2] = 0;
   out_8356727359059582717[3] = 0;
   out_8356727359059582717[4] = 0;
   out_8356727359059582717[5] = 0;
   out_8356727359059582717[6] = 1;
   out_8356727359059582717[7] = 0;
   out_8356727359059582717[8] = 0;
   out_8356727359059582717[9] = 1;
   out_8356727359059582717[10] = 0;
   out_8356727359059582717[11] = 0;
   out_8356727359059582717[12] = 0;
   out_8356727359059582717[13] = 0;
   out_8356727359059582717[14] = 0;
   out_8356727359059582717[15] = 0;
   out_8356727359059582717[16] = 0;
   out_8356727359059582717[17] = 0;
   out_8356727359059582717[18] = 0;
   out_8356727359059582717[19] = 0;
   out_8356727359059582717[20] = 0;
   out_8356727359059582717[21] = 0;
   out_8356727359059582717[22] = 0;
   out_8356727359059582717[23] = 0;
   out_8356727359059582717[24] = 0;
   out_8356727359059582717[25] = 1;
   out_8356727359059582717[26] = 0;
   out_8356727359059582717[27] = 0;
   out_8356727359059582717[28] = 1;
   out_8356727359059582717[29] = 0;
   out_8356727359059582717[30] = 0;
   out_8356727359059582717[31] = 0;
   out_8356727359059582717[32] = 0;
   out_8356727359059582717[33] = 0;
   out_8356727359059582717[34] = 0;
   out_8356727359059582717[35] = 0;
   out_8356727359059582717[36] = 0;
   out_8356727359059582717[37] = 0;
   out_8356727359059582717[38] = 0;
   out_8356727359059582717[39] = 0;
   out_8356727359059582717[40] = 0;
   out_8356727359059582717[41] = 0;
   out_8356727359059582717[42] = 0;
   out_8356727359059582717[43] = 0;
   out_8356727359059582717[44] = 1;
   out_8356727359059582717[45] = 0;
   out_8356727359059582717[46] = 0;
   out_8356727359059582717[47] = 1;
   out_8356727359059582717[48] = 0;
   out_8356727359059582717[49] = 0;
   out_8356727359059582717[50] = 0;
   out_8356727359059582717[51] = 0;
   out_8356727359059582717[52] = 0;
   out_8356727359059582717[53] = 0;
}
void h_10(double *state, double *unused, double *out_4237609122552309657) {
   out_4237609122552309657[0] = 9.8100000000000005*sin(state[1]) - state[4]*state[8] + state[5]*state[7] + state[12] + state[15];
   out_4237609122552309657[1] = -9.8100000000000005*sin(state[0])*cos(state[1]) + state[3]*state[8] - state[5]*state[6] + state[13] + state[16];
   out_4237609122552309657[2] = -9.8100000000000005*cos(state[0])*cos(state[1]) - state[3]*state[7] + state[4]*state[6] + state[14] + state[17];
}
void H_10(double *state, double *unused, double *out_8439084626704678297) {
   out_8439084626704678297[0] = 0;
   out_8439084626704678297[1] = 9.8100000000000005*cos(state[1]);
   out_8439084626704678297[2] = 0;
   out_8439084626704678297[3] = 0;
   out_8439084626704678297[4] = -state[8];
   out_8439084626704678297[5] = state[7];
   out_8439084626704678297[6] = 0;
   out_8439084626704678297[7] = state[5];
   out_8439084626704678297[8] = -state[4];
   out_8439084626704678297[9] = 0;
   out_8439084626704678297[10] = 0;
   out_8439084626704678297[11] = 0;
   out_8439084626704678297[12] = 1;
   out_8439084626704678297[13] = 0;
   out_8439084626704678297[14] = 0;
   out_8439084626704678297[15] = 1;
   out_8439084626704678297[16] = 0;
   out_8439084626704678297[17] = 0;
   out_8439084626704678297[18] = -9.8100000000000005*cos(state[0])*cos(state[1]);
   out_8439084626704678297[19] = 9.8100000000000005*sin(state[0])*sin(state[1]);
   out_8439084626704678297[20] = 0;
   out_8439084626704678297[21] = state[8];
   out_8439084626704678297[22] = 0;
   out_8439084626704678297[23] = -state[6];
   out_8439084626704678297[24] = -state[5];
   out_8439084626704678297[25] = 0;
   out_8439084626704678297[26] = state[3];
   out_8439084626704678297[27] = 0;
   out_8439084626704678297[28] = 0;
   out_8439084626704678297[29] = 0;
   out_8439084626704678297[30] = 0;
   out_8439084626704678297[31] = 1;
   out_8439084626704678297[32] = 0;
   out_8439084626704678297[33] = 0;
   out_8439084626704678297[34] = 1;
   out_8439084626704678297[35] = 0;
   out_8439084626704678297[36] = 9.8100000000000005*sin(state[0])*cos(state[1]);
   out_8439084626704678297[37] = 9.8100000000000005*sin(state[1])*cos(state[0]);
   out_8439084626704678297[38] = 0;
   out_8439084626704678297[39] = -state[7];
   out_8439084626704678297[40] = state[6];
   out_8439084626704678297[41] = 0;
   out_8439084626704678297[42] = state[4];
   out_8439084626704678297[43] = -state[3];
   out_8439084626704678297[44] = 0;
   out_8439084626704678297[45] = 0;
   out_8439084626704678297[46] = 0;
   out_8439084626704678297[47] = 0;
   out_8439084626704678297[48] = 0;
   out_8439084626704678297[49] = 0;
   out_8439084626704678297[50] = 1;
   out_8439084626704678297[51] = 0;
   out_8439084626704678297[52] = 0;
   out_8439084626704678297[53] = 1;
}
void h_13(double *state, double *unused, double *out_9082886568169051778) {
   out_9082886568169051778[0] = state[3];
   out_9082886568169051778[1] = state[4];
   out_9082886568169051778[2] = state[5];
}
void H_13(double *state, double *unused, double *out_2479385506333267970) {
   out_2479385506333267970[0] = 0;
   out_2479385506333267970[1] = 0;
   out_2479385506333267970[2] = 0;
   out_2479385506333267970[3] = 1;
   out_2479385506333267970[4] = 0;
   out_2479385506333267970[5] = 0;
   out_2479385506333267970[6] = 0;
   out_2479385506333267970[7] = 0;
   out_2479385506333267970[8] = 0;
   out_2479385506333267970[9] = 0;
   out_2479385506333267970[10] = 0;
   out_2479385506333267970[11] = 0;
   out_2479385506333267970[12] = 0;
   out_2479385506333267970[13] = 0;
   out_2479385506333267970[14] = 0;
   out_2479385506333267970[15] = 0;
   out_2479385506333267970[16] = 0;
   out_2479385506333267970[17] = 0;
   out_2479385506333267970[18] = 0;
   out_2479385506333267970[19] = 0;
   out_2479385506333267970[20] = 0;
   out_2479385506333267970[21] = 0;
   out_2479385506333267970[22] = 1;
   out_2479385506333267970[23] = 0;
   out_2479385506333267970[24] = 0;
   out_2479385506333267970[25] = 0;
   out_2479385506333267970[26] = 0;
   out_2479385506333267970[27] = 0;
   out_2479385506333267970[28] = 0;
   out_2479385506333267970[29] = 0;
   out_2479385506333267970[30] = 0;
   out_2479385506333267970[31] = 0;
   out_2479385506333267970[32] = 0;
   out_2479385506333267970[33] = 0;
   out_2479385506333267970[34] = 0;
   out_2479385506333267970[35] = 0;
   out_2479385506333267970[36] = 0;
   out_2479385506333267970[37] = 0;
   out_2479385506333267970[38] = 0;
   out_2479385506333267970[39] = 0;
   out_2479385506333267970[40] = 0;
   out_2479385506333267970[41] = 1;
   out_2479385506333267970[42] = 0;
   out_2479385506333267970[43] = 0;
   out_2479385506333267970[44] = 0;
   out_2479385506333267970[45] = 0;
   out_2479385506333267970[46] = 0;
   out_2479385506333267970[47] = 0;
   out_2479385506333267970[48] = 0;
   out_2479385506333267970[49] = 0;
   out_2479385506333267970[50] = 0;
   out_2479385506333267970[51] = 0;
   out_2479385506333267970[52] = 0;
   out_2479385506333267970[53] = 0;
}
void h_14(double *state, double *unused, double *out_868950304975759132) {
   out_868950304975759132[0] = state[6];
   out_868950304975759132[1] = state[7];
   out_868950304975759132[2] = state[8];
}
void H_14(double *state, double *unused, double *out_6126775858310484370) {
   out_6126775858310484370[0] = 0;
   out_6126775858310484370[1] = 0;
   out_6126775858310484370[2] = 0;
   out_6126775858310484370[3] = 0;
   out_6126775858310484370[4] = 0;
   out_6126775858310484370[5] = 0;
   out_6126775858310484370[6] = 1;
   out_6126775858310484370[7] = 0;
   out_6126775858310484370[8] = 0;
   out_6126775858310484370[9] = 0;
   out_6126775858310484370[10] = 0;
   out_6126775858310484370[11] = 0;
   out_6126775858310484370[12] = 0;
   out_6126775858310484370[13] = 0;
   out_6126775858310484370[14] = 0;
   out_6126775858310484370[15] = 0;
   out_6126775858310484370[16] = 0;
   out_6126775858310484370[17] = 0;
   out_6126775858310484370[18] = 0;
   out_6126775858310484370[19] = 0;
   out_6126775858310484370[20] = 0;
   out_6126775858310484370[21] = 0;
   out_6126775858310484370[22] = 0;
   out_6126775858310484370[23] = 0;
   out_6126775858310484370[24] = 0;
   out_6126775858310484370[25] = 1;
   out_6126775858310484370[26] = 0;
   out_6126775858310484370[27] = 0;
   out_6126775858310484370[28] = 0;
   out_6126775858310484370[29] = 0;
   out_6126775858310484370[30] = 0;
   out_6126775858310484370[31] = 0;
   out_6126775858310484370[32] = 0;
   out_6126775858310484370[33] = 0;
   out_6126775858310484370[34] = 0;
   out_6126775858310484370[35] = 0;
   out_6126775858310484370[36] = 0;
   out_6126775858310484370[37] = 0;
   out_6126775858310484370[38] = 0;
   out_6126775858310484370[39] = 0;
   out_6126775858310484370[40] = 0;
   out_6126775858310484370[41] = 0;
   out_6126775858310484370[42] = 0;
   out_6126775858310484370[43] = 0;
   out_6126775858310484370[44] = 1;
   out_6126775858310484370[45] = 0;
   out_6126775858310484370[46] = 0;
   out_6126775858310484370[47] = 0;
   out_6126775858310484370[48] = 0;
   out_6126775858310484370[49] = 0;
   out_6126775858310484370[50] = 0;
   out_6126775858310484370[51] = 0;
   out_6126775858310484370[52] = 0;
   out_6126775858310484370[53] = 0;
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

void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_4, H_4, NULL, in_z, in_R, in_ea, MAHA_THRESH_4);
}
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_10, H_10, NULL, in_z, in_R, in_ea, MAHA_THRESH_10);
}
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_13, H_13, NULL, in_z, in_R, in_ea, MAHA_THRESH_13);
}
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_14, H_14, NULL, in_z, in_R, in_ea, MAHA_THRESH_14);
}
void pose_err_fun(double *nom_x, double *delta_x, double *out_523538869113453706) {
  err_fun(nom_x, delta_x, out_523538869113453706);
}
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_5747904309587164908) {
  inv_err_fun(nom_x, true_x, out_5747904309587164908);
}
void pose_H_mod_fun(double *state, double *out_3742100322130266353) {
  H_mod_fun(state, out_3742100322130266353);
}
void pose_f_fun(double *state, double dt, double *out_2553755275595908816) {
  f_fun(state,  dt, out_2553755275595908816);
}
void pose_F_fun(double *state, double dt, double *out_9024859541221967422) {
  F_fun(state,  dt, out_9024859541221967422);
}
void pose_h_4(double *state, double *unused, double *out_967962618977673826) {
  h_4(state, unused, out_967962618977673826);
}
void pose_H_4(double *state, double *unused, double *out_8356727359059582717) {
  H_4(state, unused, out_8356727359059582717);
}
void pose_h_10(double *state, double *unused, double *out_4237609122552309657) {
  h_10(state, unused, out_4237609122552309657);
}
void pose_H_10(double *state, double *unused, double *out_8439084626704678297) {
  H_10(state, unused, out_8439084626704678297);
}
void pose_h_13(double *state, double *unused, double *out_9082886568169051778) {
  h_13(state, unused, out_9082886568169051778);
}
void pose_H_13(double *state, double *unused, double *out_2479385506333267970) {
  H_13(state, unused, out_2479385506333267970);
}
void pose_h_14(double *state, double *unused, double *out_868950304975759132) {
  h_14(state, unused, out_868950304975759132);
}
void pose_H_14(double *state, double *unused, double *out_6126775858310484370) {
  H_14(state, unused, out_6126775858310484370);
}
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt) {
  predict(in_x, in_P, in_Q, dt);
}
}

const EKF pose = {
  .name = "pose",
  .kinds = { 4, 10, 13, 14 },
  .feature_kinds = {  },
  .f_fun = pose_f_fun,
  .F_fun = pose_F_fun,
  .err_fun = pose_err_fun,
  .inv_err_fun = pose_inv_err_fun,
  .H_mod_fun = pose_H_mod_fun,
  .predict = pose_predict,
  .hs = {
    { 4, pose_h_4 },
    { 10, pose_h_10 },
    { 13, pose_h_13 },
    { 14, pose_h_14 },
  },
  .Hs = {
    { 4, pose_H_4 },
    { 10, pose_H_10 },
    { 13, pose_H_13 },
    { 14, pose_H_14 },
  },
  .updates = {
    { 4, pose_update_4 },
    { 10, pose_update_10 },
    { 13, pose_update_13 },
    { 14, pose_update_14 },
  },
  .Hes = {
  },
  .sets = {
  },
  .extra_routines = {
  },
};

ekf_lib_init(pose)
