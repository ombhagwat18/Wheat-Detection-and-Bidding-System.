import { Bean, Droplet, Wheat, type LucideIcon } from "lucide-react";
import arhar from "@/assets/crops/arhar.webp";
import bajra from "@/assets/crops/bajra.webp";
import barley from "@/assets/crops/barley.webp";
import gram from "@/assets/crops/gram.webp";
import jowar from "@/assets/crops/jowar.webp";
import maize from "@/assets/crops/maize.webp";
import mustard from "@/assets/crops/mustard.webp";
import paddy from "@/assets/crops/paddy.webp";
import rice from "@/assets/crops/rice.webp";
import soybean from "@/assets/crops/soybean.webp";
import wheat from "@/assets/crops/wheat.webp";

export type CropGroup = "Cereal" | "Pulse" | "Oilseed";

export const GROUP_ICON: Record<CropGroup, LucideIcon> = { Cereal: Wheat, Pulse: Bean, Oilseed: Droplet };

export interface CropCredit {
  title: string;
  author: string;
  licence: string;
  licenceUrl: string;
  source: string;
}

export interface CropInfo {
  /** Plain name anyone can read. */
  name: string;
  /** Common Hindi name used in mandis. */
  hindi: string;
  group: CropGroup;
  photo: string;
  credit: CropCredit;
}

const BY_SA_3 = { licence: "CC BY-SA 3.0", licenceUrl: "https://creativecommons.org/licenses/by-sa/3.0/" };
const BY_SA_4 = { licence: "CC BY-SA 4.0", licenceUrl: "https://creativecommons.org/licenses/by-sa/4.0/" };
const BY_2 = { licence: "CC BY 2.0", licenceUrl: "https://creativecommons.org/licenses/by/2.0/" };
const commons = (file: string) => `https://commons.wikimedia.org/wiki/File:${file}`;

/** Keyed by the exact Agmarknet commodity spelling the backend stores. */
export const CROPS: Record<string, CropInfo> = {
  Wheat: {
    name: "Wheat", hindi: "गेहूँ", group: "Cereal", photo: wheat,
    credit: { title: "Wheatberries", author: "zandland", ...BY_SA_3, source: commons("Wheatberries.jpg") },
  },
  "Paddy(Dhan)(Common)": {
    name: "Paddy", hindi: "धान", group: "Cereal", photo: paddy,
    credit: { title: "Paddy grain", author: "ARYAN MURMU", ...BY_SA_4, source: commons("Paddy_grain.jpg") },
  },
  Rice: {
    name: "Rice", hindi: "चावल", group: "Cereal", photo: rice,
    credit: { title: "Thai jasmine rice uncooked", author: "Takeaway", ...BY_SA_3, source: commons("Thai_jasmine_rice_uncooked.jpg") },
  },
  Maize: {
    name: "Maize (corn)", hindi: "मक्का", group: "Cereal", photo: maize,
    credit: { title: "Corn kernels", author: "Danielgrad", ...BY_SA_3, source: commons("Corn_kernels.jpg") },
  },
  "Bajra(Pearl Millet/Cumbu)": {
    name: "Bajra (pearl millet)", hindi: "बाजरा", group: "Cereal", photo: bajra,
    credit: { title: "Food grain pearl millet 1", author: "Sengai Podhuvan", ...BY_SA_3, source: commons("Food_grain_pearl_millet_1.jpg") },
  },
  "Jowar(Sorghum)": {
    name: "Jowar (sorghum)", hindi: "ज्वार", group: "Cereal", photo: jowar,
    credit: { title: "Ohavi Sorghum Seeds", author: "संतोष गोरे", ...BY_SA_4, source: commons("Ohavi_Sorghum_Seeds.jpg") },
  },
  "Barley (Jau)": {
    name: "Barley", hindi: "जौ", group: "Cereal", photo: barley,
    credit: { title: "Hordeum (grain)", author: "Davidbena", ...BY_SA_4, source: commons("Hordeum_(grain).jpg") },
  },
  "Bengal Gram(Gram)(Whole)": {
    name: "Chana (gram)", hindi: "चना", group: "Pulse", photo: gram,
    credit: { title: "Ordinary chickpeas in a ceramic bowl", author: "AlixSaz", ...BY_SA_4, source: commons("Ordinary_chickpeas_in_a_ceramic_bowl.jpg") },
  },
  "Arhar (Tur/Red Gram)(Whole)": {
    name: "Arhar (tur)", hindi: "अरहर / तूर", group: "Pulse", photo: arhar,
    credit: { title: "Cajanus cajan MHNT.BOT.2015.2.47", author: "Roger Culos", ...BY_SA_3, source: commons("Cajanus_cajan_MHNT.BOT.2015.2.47.jpg") },
  },
  Mustard: {
    name: "Mustard seed", hindi: "सरसों", group: "Oilseed", photo: mustard,
    credit: { title: "Mustard Seeds (Sarson)", author: "Ajay Suresh", ...BY_2, source: commons("Mustard_Seeds_(Sarson)_(49696132737).jpg") },
  },
  Soyabean: {
    name: "Soybean", hindi: "सोयाबीन", group: "Oilseed", photo: soybean,
    credit: { title: "Glycine max 003", author: "H. Zell", ...BY_SA_3, source: commons("Glycine_max_003.JPG") },
  },
};

export function cropInfo(commodity: string): CropInfo | undefined {
  return CROPS[commodity];
}
