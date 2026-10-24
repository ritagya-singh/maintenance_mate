import { Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import Home from "./pages/Home";
import Ask from "./pages/Ask";
import Machines from "./pages/Machines";
import MachineDetail from "./pages/MachineDetail";
import Guides from "./pages/Guides";
import GuideDetail from "./pages/GuideDetail";
import RepairHistory from "./pages/RepairHistory";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="ask" element={<Ask />} />
        <Route path="machines" element={<Machines />} />
        <Route path="machines/:id" element={<MachineDetail />} />
        <Route path="guides" element={<Guides />} />
        <Route path="guides/:id" element={<GuideDetail />} />
        <Route path="history" element={<RepairHistory />} />
        <Route path="*" element={<p>This page doesn’t exist. Use the menu to go back.</p>} />
      </Route>
    </Routes>
  );
}
