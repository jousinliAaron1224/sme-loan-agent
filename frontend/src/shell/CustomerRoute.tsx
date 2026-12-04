// #/customer：客戶端（組員的 AI 金融夥伴，照抄進 frontend/src/partner/，README 第 19 節）。不在行員外框裡、不用登入。
import { CustomerApp } from "../partner/CustomerApp";

export function CustomerRoute() {
  return <CustomerApp />;
}
